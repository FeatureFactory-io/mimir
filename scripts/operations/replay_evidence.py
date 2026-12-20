"""Replay one retained staging transition after verifying the interrupted original incident."""
from datetime import UTC,datetime,timedelta
import json
from typing import Any
import boto3

from .drill_admission import BUCKET,active_trial,claim,read_record
from .qualification_alarm import normalize
from .stage_web_recovery import EXPECTED_DATABASE,EXPECTED_REVISION
from .trial_interruption import MACHINE,STAGE

QUEUE="https://sqs.us-east-1.amazonaws.com/411113550285/mimir-qualification-incidents"


def original_attempts(history: list[dict], first: str) -> str:
    """Match the first failed attempt, retained incident and successful second dispatch.

    :param history: Complete history of the original Standard execution.
    :param first: Provider ARN of the single intentionally interrupted build.
    :return: ARN of its distinct recovery attempt.
    :raises ValueError: If another execution path or repeated build appears.
    """
    trace=[]
    builds=[]
    for row in history:
        kind=row["type"]
        if kind=="TaskSubmitted":
            task=json.loads(row["taskSubmittedEventDetails"]["output"])
            if "Build" in task:
                builds.append(task["Build"]["Arn"])
                trace.append("build")
        elif kind=="TaskFailed":
            trace.append("failure")
        elif kind=="TaskStateEntered":
            state=row["stateEnteredEventDetails"]["name"]
            if state in {"RetainFailure","ResumeDispatch"}:trace.append(state)
        elif kind=="ExecutionSucceeded":
            trace.append("success")
    if (trace!=["build","failure","RetainFailure","ResumeDispatch","build","success"] or
            len(builds)!=2 or builds[0]!=first or builds[0]==builds[1]):
        raise ValueError("Unverified original interruption and resumption")
    return builds[1]


def _command(aws: Any, event: str, since: datetime) -> str:
    ssm=aws.client("ssm")
    pages=ssm.get_paginator("list_commands").paginate(InstanceId=STAGE,Filters=[
        {"key":"InvokedAfter","value":since.isoformat()},{"key":"DocumentName","value":"MimirRecoverQualificationWeb"}])
    cmd,=(c["CommandId"] for page in pages for c in page["Commands"] if c["Comment"]==f"Heimdall cloud alarm {event}")
    r=ssm.get_command_invocation(CommandId=cmd,InstanceId=STAGE)
    lines=r["StandardOutputContent"].splitlines()
    if (r["Status"]!="Success" or f"Stage action=start revision={EXPECTED_REVISION} database={EXPECTED_DATABASE}" not in lines
            or "private staged sign-in and dashboard passed" not in lines):
        raise ValueError("The normal worker did not restore the original staged journey")
    return cmd


def _verified(aws: Any, s3: Any, arm: dict, stop: dict) -> tuple[dict,dict] | None:
    event=stop["event"]
    client=aws.client("stepfunctions")
    execution=client.describe_execution(executionArn=MACHINE+event)
    if execution["status"]!="SUCCEEDED":return None
    envelope,_=read_record(s3,f"provider/staging/transitions/{event}.json")
    if normalize(envelope)!=json.loads(execution["input"]):raise ValueError("Original provider input changed")
    pages=client.get_paginator("get_execution_history").paginate(executionArn=MACHINE+event)
    retry=original_attempts([e for p in pages for e in p["events"]],stop["build"])
    builds={b["arn"]:b for b in aws.client("codebuild").batch_get_builds(ids=[retry,stop["build"]])["builds"]}
    if builds[stop["build"]]["buildStatus"]!="STOPPED" or builds[retry]["buildStatus"]!="SUCCEEDED":
        raise ValueError("Provider did not confirm interrupted and resumed worker outcomes")
    evidence=dict(event=event,interrupted=stop["build"],recovered=retry,execution=execution["executionArn"],
                  command=_command(aws,event,datetime.fromisoformat(arm["armed"])))
    return envelope,evidence


def _has(s3: Any,key: str) -> bool:
    return any(o["Key"]==key for o in s3.list_objects_v2(Bucket=BUCKET,Prefix=key,MaxKeys=1).get("Contents",[]))


def handler(event: dict, context: object) -> dict:
    """Replay the archived original only after normal mitigation and continued isolation.

    :param event: Native scheduler heartbeat.
    :param context: Cloud execution context.
    :return: Current replay state or provider evidence for this trial.
    :raises ValueError: If original custody or recovery authority changes.
    """
    aws=boto3.Session(region_name="us-east-1")
    s3=aws.client("s3")
    admitted=active_trial(s3,datetime.now(UTC))
    if not admitted:return {"state":"inactive"}
    arm,pulse=admitted
    prefix=f"drills/{arm['trial']}/"
    if _has(s3,prefix+"replay/verified.json"):return {"state":"verified"}
    if not _has(s3,prefix+"interruption/stop.json"):return {"state":"waiting-for-interruption"}
    stop,_=read_record(s3,prefix+"interruption/stop.json")
    result=_verified(aws,s3,arm,stop)
    if result is None:return {"state":"waiting-for-recovery"}
    envelope,evidence=result
    if active_trial(s3,datetime.now(UTC))!=(arm,pulse):raise ValueError("Workstation isolation changed")
    if _has(s3,prefix+"replay/sent.json"):
        return _readback(aws,s3,prefix,evidence)
    if not claim(s3,prefix+"replay/claim.json",evidence):return {"state":"original-replay-owned"}
    message=aws.client("sqs").send_message(QueueUrl=QUEUE,MessageBody=json.dumps(envelope,sort_keys=True))
    claim(s3,prefix+"replay/sent.json",evidence|{"message":message["MessageId"]})
    return {"state":"original-replayed"}


def _readback(aws: Any,s3: Any,prefix: str,evidence: dict) -> dict:
    sent,meta=read_record(s3,prefix+"replay/sent.json")
    for key,value in evidence.items():
        if sent[key]!=value:raise ValueError("Original side effects changed after replay")
    logs=aws.client("logs")
    entries=logs.filter_log_events(logGroupName="/aws/lambda/mimir-qualification-alarm",
        startTime=int((meta["LastModified"]-timedelta(seconds=3)).timestamp()*1000),
        filterPattern='"Existing incident" "'+evidence["execution"]+'"')["events"]
    matches=[r for r in entries if f"Existing incident {evidence['execution']} SUCCEEDED SQS {sent['message']}" in r["message"]]
    if not matches:return {"state":"awaiting-duplicate-receipt"}
    claim(s3,prefix+"replay/verified.json",evidence|{"message":sent["message"],"log_event":matches[-1]["eventId"]})
    return {"state":"verified"}
