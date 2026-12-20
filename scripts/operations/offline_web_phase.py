"""Advance an authorized workstation-offline trial after its original delivery completes."""
import json
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.request import Request, urlopen

import boto3

from .drill_admission import BUCKET, active_trial, claim, read_record
from .offline_release_evidence import LISTENER, native_start, original_delivery
from .pos05_driver import _healthy
from .stage_web_recovery import EXPECTED_DATABASE, EXPECTED_IMAGE, EXPECTED_REVISION

STAGE = "i-06d1513b2028ffa48"
ENV = "e-nqpq6zmmpb"
DOC = "MimirPOS05ExerciseWeb"
SHA = "ff3e262d0da3b8f642de1c7bc8be75fde4d62780f3483ec9192b0c1cd5fd1ebb"
Record = dict[str, Any]


def _github(path: str) -> Record:
    request = Request("https://api.github.com/repos/FeatureFactory-io/mimir/actions/"+path,
                      headers={"Accept":"application/vnd.github+json","User-Agent":"mimir-pos05-web-phase"})
    with urlopen(request,timeout=8) as reply:
        return json.load(reply)


def _optional(s3: Any, key: str) -> Record | None:
    result = s3.list_objects_v2(Bucket=BUCKET, Prefix=key, MaxKeys=1)
    if not any(item["Key"] == key for item in result.get("Contents", [])):
        return None
    return read_record(s3, key)[0]


def _journey(aws: Any, run: int, stopped: datetime) -> str:
    env, = aws.client("elasticbeanstalk").describe_environments(EnvironmentIds=[ENV])["Environments"]
    if any(env.get(k)!=v for k,v in dict(EnvironmentId=ENV,EnvironmentName="mimir-stage-qual",
            ApplicationName="mimir-qualification",Status="Ready",VersionLabel=f"qual-ci-{run}").items()):
        raise ValueError("Current isolated environment differs from the original deployment")
    ssm = aws.client("ssm")
    pages = ssm.get_paginator("list_commands").paginate(InstanceId=STAGE,Filters=[
        {"key":"InvokedAfter","value":stopped.isoformat()},{"key":"DocumentName","value":"MimirQualificationJourney"}])
    command, = (c["CommandId"] for page in pages for c in page["Commands"] if c["Comment"]==f"Mimir CI {run}")
    result = ssm.get_command_invocation(CommandId=command,InstanceId=STAGE)
    lines = result["StandardOutputContent"].splitlines()
    if result["Status"]!="Success" or lines.count("private staged sign-in and dashboard passed")!=2:
        raise ValueError("Original sign-in/dashboard journey did not pass across the restart")
    if EXPECTED_IMAGE not in lines or f"{EXPECTED_REVISION} {EXPECTED_DATABASE}" not in lines:
        raise ValueError("Original journey used a different image or staging database")
    return command


def _restoration(aws: Any, run: int, job: int, stopped: datetime) -> tuple[str,str]:
    ssm = aws.client("ssm")
    filters=[{"Key":"DocumentNamePrefix","Values":["MimirRecoverOriginalStagingJob"]},
             {"Key":"StartTimeAfter","Values":[stopped.isoformat()]}]
    pages=ssm.get_paginator("describe_automation_executions").paginate(Filters=filters)
    found=[]
    for page in pages:
        for meta in page["AutomationExecutionMetadataList"]:
            if meta["DocumentName"]=="MimirRecoverOriginalStagingJob" and meta["AutomationExecutionStatus"]=="Success":
                x=ssm.get_automation_execution(AutomationExecutionId=meta["AutomationExecutionId"])["AutomationExecution"]
                if x["Parameters"]=={"Run":[str(run)],"Job":[str(job)]}:
                    found.append(x)
    execution,=found
    send,=(s for s in execution["StepExecutions"] if s["StepName"]=="Send")
    command,=send["Outputs"]["Command"]
    native_start(ssm.get_command_invocation(CommandId=command,InstanceId=LISTENER),stopped)
    return execution["AutomationExecutionId"],command


def _evidence(aws: Any, owner: Record, fault: Record) -> Record | None:
    run = owner["run"]
    if type(run) is not int or run<=0 or (owner["driver"],owner["trial"])!=(fault["driver"],fault["trial"]):
        raise ValueError("Original deployment and listener command have different owners")
    report=_github(f"runs/{run}")
    if report["status"]!="completed":
        return None
    jobs=_github(f"runs/{run}/jobs?per_page=100")
    if jobs["total_count"]!=len(jobs["jobs"]):raise ValueError("Partial job inventory")
    job=original_delivery(run,report,jobs["jobs"])
    stop=aws.client("ssm").get_command_invocation(CommandId=fault["command"],InstanceId=LISTENER)
    if stop["DocumentName"]!="MimirPOS05ExerciseListener" or stop["Status"]!="Success":
        raise ValueError("Missing original listener fault receipt")
    stopped=datetime.fromisoformat(stop["ExecutionEndDateTime"])
    automation,started=_restoration(aws,run,job,stopped)
    return dict(run=run,job=job,automation=automation,start=started,journey=_journey(aws,run,stopped))


def handler(event: Record, context: object) -> Record:
    """Apply the isolated web exercise after the cloud verifies the original run.

    :param event: Scheduled AWS tick.
    :param context: Lambda execution context.
    :return: Trial state and any immutable SSM receipt.
    :raises ValueError: If the controls cannot verify continued authority or custody.
    """
    aws=boto3.Session(region_name="us-east-1")
    s3=aws.client("s3")
    now=datetime.now(UTC)
    admitted=active_trial(s3,now)
    if not admitted:return {"state":"inactive"}
    arm,pulse=admitted
    trial=arm["trial"]
    prefix=f"drills/{trial}/"
    if _optional(s3,prefix+"web/claim.json"):return {"state":"claimed"}
    owner=_optional(s3,prefix+"driver/original-run.json")
    if not owner:return {"state":"awaiting-original-run"}
    fault=read_record(s3,prefix+"driver/fault-command.json")[0]
    evidence=_evidence(aws,owner,fault)
    if evidence is None:return {"state":"awaiting-completion"}
    return _exercise(aws,trial,pulse,arm,evidence)


def _exercise(aws: Any, trial: str, pulse: str, arm: Record, evidence: Record) -> Record:
    now=datetime.now(UTC)
    _healthy(aws,now)
    s3=aws.client("s3")
    if active_trial(s3,datetime.now(UTC))!=(arm,pulse) or datetime.fromisoformat(arm["deadline"])-now<timedelta(minutes=25):
        raise ValueError("Web exercise has insufficient remaining isolated time")
    prefix=f"drills/{trial}/web/"
    if not claim(s3,prefix+"claim.json",evidence|{"pulse":pulse}):return {"state":"claimed"}
    command=aws.client("ssm").send_command(DocumentName=DOC,DocumentVersion="1",DocumentHashType="Sha256",
        DocumentHash=SHA,InstanceIds=[STAGE],Parameters={"Trial":[trial]},Comment="Offline isolated web exercise "+trial)["Command"]["CommandId"]
    claim(s3,prefix+"command.json",evidence|{"command":command})
    return {"state":"web-command-issued","command":command}
