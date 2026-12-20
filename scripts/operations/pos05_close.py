"""Collect the cloud-side POS-05 verdict before the operator reconnects."""
from datetime import UTC, datetime, timedelta
import json
from typing import Any

import boto3

from .drill_admission import BUCKET, active_trial, claim, read_record

GROUP="/mimir/operations/heimdall-worker"
PROD="/aws/lambda/mimir-cloud-production-observer"
MAX_GAP=timedelta(minutes=7)


def continuity(rows: list[dict], start: datetime, recovered: datetime, end: datetime) -> bool:
    """Require production observations across laptop silence and after verified staging recovery.

    :param rows: Independently logged production observations.
    :param start: S3 timestamp of the final workstation pulse.
    :param recovered: Successful original worker completion time.
    :param end: Cloud evidence cutoff.
    :return: True when all expected observations are healthy without a coverage gap.
    """
    times=[]
    for row in rows:
        at=datetime.fromisoformat(row["observed"])
        if not start<=at<=end:
            continue
        if row["state"]!="healthy" or any(row["journey"].get(k)!=v for k,v in {"database":"ok","home":200,"login":200}.items()):
            return False
        times.append(at)
    times.sort()
    span=[start,*times,end]
    return bool(times and times[-1]>=recovered and all(b-a<=MAX_GAP for a,b in zip(span,span[1:])))


def replacement_grants(arm: dict, lines: list[str], number: int, start: datetime, end: datetime) -> dict:
    """Verify fresh provider grants from the actual recovered worker after both originals expired.

    :param arm: Original baseline expirations.
    :param lines: Verified original recovery build's own logs.
    :param number: Actual CodeBuild build number.
    :param start: AWS build start.
    :param end: AWS build end.
    :return: Nonsecret newly observed expiration timestamps.
    :raises ValueError: On missing or ambiguous grants, or overlapping baseline credentials.
    """
    actor=f"arn:aws:sts::411113550285:assumed-role/MimirHeimdallQualificationRecovery/heimdall-stage-{number}"
    prefixes={"aws_expires":f"AWS recovery actor {actor} expires ","github_expires":"GitHub installation grant expires "}
    result={}
    for field,prefix in prefixes.items():
        value,=[line.removeprefix(prefix) for line in lines if line.startswith(prefix)]
        if not datetime.fromisoformat(arm[field])<start<=end<datetime.fromisoformat(value):
            raise ValueError("Original or replacement grant does not bound this recovery")
        result[field]=value
    return result


def _worker(aws: Any, arm: dict, replay: dict) -> tuple[dict, datetime]:
    cb=aws.client("codebuild")
    build,=cb.batch_get_builds(ids=[replay["recovered"]])["builds"]
    project,=cb.batch_get_projects(names=["mimir-heimdall-worker"])["projects"]
    env={x["name"]:x["value"] for x in build["environment"]["environmentVariables"]}
    if (build["arn"]!=replay["recovered"] or build["buildStatus"]!="SUCCEEDED" or build["serviceRole"]!=project["serviceRole"]
            or build["source"]!=project["source"] or build["initiator"]!="states/MimirHeimdallStageIncident"
            or build["logs"]["groupName"]!=GROUP or env["HEIMDALL_EVENT_ID"]!=replay["event"]
            or env["HEIMDALL_TASK"]!="staging-health" or env["HEIMDALL_SIGNAL"]!="ALARM"):
        raise ValueError("Unverified second attempt")
    args=dict(logGroupName=GROUP,logStreamName=build["logs"]["streamName"],startFromHead=True)
    lines=[]
    while True:
        page=aws.client("logs").get_log_events(**args)
        lines.extend(e["message"].strip() for e in page["events"])
        if args.get("nextToken")==page["nextForwardToken"]:
            break
        args["nextToken"]=page["nextForwardToken"]
    if (lines.count("Stage recovery receipt "+replay["command"])!=1 or
            lines.count("GitHub actor featurefactory-mimir-heimdall[bot], Mimir revision "+env["HEIMDALL_REVISION"])!=1):
        raise ValueError("Missing original provider identities or mitigation")
    return replacement_grants(arm,lines,build["buildNumber"],build["startTime"],build["endTime"]),build["endTime"]


def _production(aws: Any, start: datetime, end: datetime) -> list[dict]:
    pages=aws.client("logs").get_paginator("filter_log_events").paginate(logGroupName=PROD,
        startTime=int(start.timestamp()*1000),endTime=int(end.timestamp()*1000),filterPattern='{ $.state = * }')
    return [json.loads(e["message"]) for page in pages for e in page["events"]]


def _evidence(aws: Any, arm: dict, base: str, latest: dict, now: datetime) -> dict | None:
    s3=aws.client("s3")
    keys=("driver/original-run.json","driver/fault-command.json","web/command.json","interruption/stop.json",
          "replay/verified.json","owner/verified.json")
    records={key:read_record(s3,base+key) for key in keys}
    original,fault,web,stop,replay,owner=(records[k][0] for k in keys)
    if (original["trial"]!=arm["trial"] or fault["trial"]!=arm["trial"] or original["run"]!=web["run"]
            or stop["event"]!=replay["event"] or stop["build"]!=replay["interrupted"]
            or owner["event"]!=replay["event"] or owner["replay"]!=replay["message"]
            or set(owner["deliveries"])!={"escalated","recovered"}):
        raise ValueError("Different original incidents in completion receipts")
    grants,recovered=_worker(aws,arm,replay)
    rows=_production(aws,latest["LastModified"],now)
    if not continuity(rows,latest["LastModified"],recovered,now):
        return None
    alarm,=aws.client("cloudwatch").describe_alarms(AlarmNames=["mimir-qualification-healthy-hosts"])["MetricAlarms"]
    if alarm["StateValue"]!="OK" or alarm["StateTransitionedTimestamp"]<=latest["LastModified"]:
        return None
    return dict(trial=arm["trial"],cloud_status="verified",physical_disconnect="awaiting-operator-attestation",
                checked=now.isoformat(),pulse_version=latest["VersionId"],last_seen=latest["LastModified"].isoformat(),
                original_grants={k:arm[k] for k in grants},baseline=arm["baseline"],replacement_grants=grants,
                recovery=replay,private_deployment=web,owner=owner,
                version_ids={k:v[1]["VersionId"] for k,v in records.items()},production_requests=[r["request"] for r in rows])


def handler(event: dict, context: object) -> dict:
    """Close the authorized trial using the original arm ETag after evidence and silence agree."""
    aws=boto3.Session(region_name="us-east-1")
    s3=aws.client("s3")
    now=datetime.now(UTC)
    source=s3.get_object(Bucket=BUCKET,Key="drills/active.json")
    arm=json.loads(source["Body"].read())
    if not arm.get("active"):
        if arm.get("trial") and (arm.get("cloud_status") or arm.get("verdict")):
            claim(s3, f"drills/{arm['trial']}/outcome.json", arm)
        return {"state":"inactive"}
    if now>datetime.fromisoformat(arm["deadline"]):
        expired={"active":False,"trial":arm["trial"],"cloud_status":"expired-unqualified",
                 "arm_version":source["VersionId"],"checked":now.isoformat()}
        s3.put_object(Bucket=BUCKET,Key="drills/active.json",Body=json.dumps(expired).encode(),ContentType="application/json",IfMatch=source["ETag"])
        return {"state":"expired-unqualified","trial":arm["trial"]}
    if arm.get("mode") == "awaiting-disconnect":
        from .disconnect_start import advance
        return advance(aws, arm, source["ETag"], now)
    admitted=active_trial(s3,now)
    if admitted is None or admitted[0]!=arm:
        return {"state":"waiting-for-admission"}
    base=f"drills/{arm['trial']}/"
    key=base+"owner/verified.json"
    if not any(o["Key"]==key for o in s3.list_objects_v2(Bucket=BUCKET,Prefix=key,MaxKeys=1).get("Contents",[])):
        return {"state":"waiting-for-owner-and-replay"}
    _,latest=read_record(s3,base+"laptop-pulse.json")
    bug=None
    if arm.get("bug_report_digest"):
        key=base+"bug/verified.json"
        if not s3.list_objects_v2(Bucket=BUCKET,Prefix=key,MaxKeys=1).get("Contents"):
            return {"state":"awaiting-autonomous-bug-repair"}
        bug,metadata=read_record(s3,key)
        if bug["trial"]!=arm["trial"] or bug["pulse"]!=admitted[1]:
            raise ValueError("Different bug trial or workstation pulse")
        bug=bug|{"proof_version":metadata["VersionId"]}
    proof=_evidence(aws,arm,base,latest,now)
    if proof is None:
        return {"state":"awaiting-continuity"}
    if bug:
        proof["github_bug"]=bug
    if active_trial(s3,datetime.now(UTC))!=admitted or latest["VersionId"]!=admitted[1]:
        raise ValueError("Workstation returned during evidence collection")
    key=base+"cloud-verdict.json"
    claim(s3,key,proof)
    saved,meta=read_record(s3,key)
    if saved["pulse_version"]!=admitted[1] or saved["recovery"]!=proof["recovery"]:
        raise ValueError("Original cloud verdict changed")
    closed={"active":False,"trial":arm["trial"],"verdict":key,"version":meta["VersionId"],"arm_version":source["VersionId"]}
    s3.put_object(Bucket=BUCKET,Key="drills/active.json",Body=json.dumps(closed).encode(),ContentType="application/json",IfMatch=source["ETag"])
    return {"state":"cloud-verified","trial":arm["trial"],"version":meta["VersionId"]}
