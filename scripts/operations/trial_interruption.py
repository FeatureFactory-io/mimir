"""Interrupt only the first pre-action staging worker in an admitted offline exercise."""
from datetime import UTC,datetime
import json
from typing import Any,Mapping
from uuid import UUID

import boto3

from .drill_admission import BUCKET,active_trial,claim,read_record
from .qualification_alarm import normalize

PROJECT="mimir-heimdall-worker"
ACCOUNT="411113550285"
REGION="us-east-1"
PREFIX=f"arn:aws:codebuild:{REGION}:{ACCOUNT}:build/{PROJECT}:"
MACHINE=f"arn:aws:states:{REGION}:{ACCOUNT}:execution:MimirHeimdallStageIncident:"
STAGE="i-06d1513b2028ffa48"
PRE_ACTION={"SUBMITTED","QUEUED","PROVISIONING","DOWNLOAD_SOURCE","INSTALL","PRE_BUILD"}


def interruption_candidate(build: Mapping[str,Any], arn: str, fault_time: datetime) -> str | None:
    """Admit an in-progress, pre-action staging worker created after this web fault.

    :param build: Independent CodeBuild API readback.
    :param arn: Build named by a native CodeBuild event.
    :param fault_time: AWS completion timestamp of the trial’s web stop command.
    :return: Original transition UUID, or None for an ineligible build.
    :raises ValueError: If an otherwise eligible build carries a malformed event ID.
    """
    required={"arn":arn,"projectName":PROJECT,"initiator":"states/MimirHeimdallStageIncident","buildStatus":"IN_PROGRESS"}
    if not arn.startswith(PREFIX) or any(build.get(k)!=v for k,v in required.items()):
        return None
    if build["currentPhase"] not in PRE_ACTION or build["startTime"]<=fault_time:
        return None
    env={v["name"]:v["value"] for v in build["environment"]["environmentVariables"]}
    if env.get("HEIMDALL_TASK")!="staging-health" or env.get("HEIMDALL_SIGNAL")!="ALARM":
        return None
    return str(UUID(env["HEIMDALL_EVENT_ID"]))


def _dispatch_owner(aws: Any, s3: Any, event: str, arn: str, stopped: datetime) -> bool:
    raw,_=read_record(s3,f"provider/staging/transitions/{event}.json")
    signal=normalize(raw)
    if signal["event"]!=event or signal["state"]!="ALARM" or datetime.fromisoformat(signal["transition"])<=stopped:
        return False
    client=aws.client("stepfunctions")
    execution=client.describe_execution(executionArn=MACHINE+event)
    if execution["status"]!="RUNNING" or json.loads(execution["input"])!=signal:
        return False
    history=client.get_execution_history(executionArn=MACHINE+event,maxResults=100)
    if history.get("nextToken"):
        return False
    submitted=[json.loads(e["taskSubmittedEventDetails"]["output"]).get("Build",{}).get("Arn")
               for e in history["events"] if e["type"]=="TaskSubmitted"]
    return submitted==[arn]


def _original_fault(aws: Any, trial: str, command: str) -> datetime:
    result=aws.client("ssm").get_command_invocation(CommandId=command,InstanceId=STAGE)
    if result["DocumentName"]!="MimirPOS05ExerciseWeb" or result["Status"]!="Success":
        raise ValueError("Missing completed trial web fault")
    if f"Web fault active trial={trial} container=" not in result["StandardOutputContent"]:
        raise ValueError("The trial does not own this web outage")
    return datetime.fromisoformat(result["ExecutionEndDateTime"])


def handler(event: Mapping[str,Any], context: object) -> dict:
    """Stop the single verified original attempt before its worker action runs.

    :param event: Native CodeBuild event restricted to the recovery project.
    :param context: Lambda context for this event.
    :return: Inactive, ineligible, or the original interrupted build receipt.
    :raises ValueError: If the event or the active trial’s authority is inconsistent.
    """
    aws=boto3.Session(region_name=REGION)
    s3=aws.client("s3")
    admitted=active_trial(s3,datetime.now(UTC))
    if not admitted:return {"state":"inactive"}
    detail=event["detail"]
    arn=detail["build-id"]
    expected={"account":ACCOUNT,"region":REGION,"source":"aws.codebuild","resources":[arn]}
    if any(event.get(k)!=v for k,v in expected.items()) or not arn.startswith(PREFIX) or detail.get("project-name")!=PROJECT:
        raise ValueError("Unexpected CodeBuild event")
    arm,pulse=admitted
    trial=arm["trial"]
    # Other scheduled workers cannot own a trial which has not reached its web phase.
    prefix=f"drills/{trial}/web/"
    if not s3.list_objects_v2(Bucket=BUCKET,Prefix=prefix+"command.json",MaxKeys=1).get("Contents"):
        return {"state":"awaiting-web-fault"}
    fault,_=read_record(s3,prefix+"command.json")
    return _interrupt(aws,arm,pulse,arn,_original_fault(aws,trial,fault["command"]))


def _interrupt(aws: Any, arm: dict, pulse: str, arn: str, stopped: datetime) -> dict:
    builds=aws.client("codebuild")
    s3=aws.client("s3")
    build,=builds.batch_get_builds(ids=[arn])["builds"]
    original=interruption_candidate(build,arn,stopped)
    if not original or not _dispatch_owner(aws,s3,original,arn,stopped):
        return {"state":"ineligible"}
    if active_trial(s3,datetime.now(UTC))!=(arm,pulse):
        raise ValueError("Workstation isolation changed")
    prefix=f"drills/{arm['trial']}/interruption/"
    receipt={"event":original,"build":arn,"phase":build["currentPhase"]}
    if not claim(s3,prefix+"claim.json",receipt):
        return {"state":"previously-claimed"}
    current,=builds.batch_get_builds(ids=[arn])["builds"]
    if interruption_candidate(current,arn,stopped)!=original:
        return {"state":"past-pre-action-phase"}
    result=builds.stop_build(id=arn)["build"]
    if result["arn"]!=arn:raise ValueError("Different original build in stop receipt")
    claim(s3,prefix+"stop.json",receipt|{"requested":datetime.now(UTC).isoformat()})
    return {"state":"interrupted","event":original}
