"""Retain source-provider evidence before CI logs and native command history expire."""
from datetime import UTC, datetime
import json
import re
from typing import Any
from urllib.request import Request, urlopen
from uuid import UUID

import boto3
from botocore.exceptions import ClientError

from .offline_release_evidence import original_delivery
from .stage_web_recovery import EXPECTED_DATABASE, EXPECTED_IMAGE, EXPECTED_REVISION

BUCKET="mimir-heimdall-operations-411113550285-us-east-1"
GROUP="/mimir/operations/heimdall-worker"
PROJECT="mimir-heimdall-worker"
BUILD="arn:aws:codebuild:us-east-1:411113550285:build/"+PROJECT+":"
INSTANCE="i-06d1513b2028ffa48"
STAGE="e-nqpq6zmmpb"


def witnessed_release(lines: list[str], event: str, revision: str) -> tuple[str,str]:
    """Extract bound provider identifiers from a completed normal-worker log.

    :param lines: Original CloudWatch stream lines.
    :param event: Event read from the provider build environment.
    :param revision: Pinned worker revision.
    :return: Certified EB label and original AWS journey command ID.
    :raises ValueError: If the log is ambiguous or records a different outcome.
    """
    actor=f"GitHub actor featurefactory-mimir-heimdall[bot], Mimir revision {revision}"
    if not re.fullmatch("[0-9a-f]{40}",revision) or lines.count(actor)!=1:
        raise ValueError("Unverified GitHub actor or worker revision")
    command,=[str(UUID(line.removeprefix("Verified original CI journey "))) for line in lines
              if line.startswith("Verified original CI journey ")]
    verdict,=[json.loads(line) for line in lines if line.startswith('{"event":')]
    if (verdict["event"]!=event or verdict["alarm"]!="OK" or verdict["decision"]!="OBSERVE"
            or not re.fullmatch("qual-ci-[1-9][0-9]*",verdict["version"])):
        raise ValueError("Original preflight did not certify the deployed label")
    return verdict["version"],command


def _logs(logs: Any, stream: str) -> list[str]:
    args=dict(logGroupName=GROUP,logStreamName=stream,startFromHead=True)
    result=[]
    while True:
        page=logs.get_log_events(**args)
        result.extend(e["message"].strip() for e in page["events"])
        if args.get("nextToken")==page["nextForwardToken"]:
            return result
        args["nextToken"]=page["nextForwardToken"]


def _job(path: str) -> dict:
    request=Request("https://api.github.com/repos/FeatureFactory-io/mimir/actions/"+path,
                    headers={"User-Agent":"mimir-stage-release-certificate","Accept":"application/vnd.github+json"})
    with urlopen(request,timeout=12) as response:
        return json.load(response)


def certificate(aws: Any, arn: str) -> dict | None:
    """Verify production-installed worker source, original CI job and real AWS invocation.

    :param aws: Independent archive workload session.
    :param arn: Normal worker build ARN from the provider transition.
    :return: Nonsecret release certificate for a healthy preflight.
    :raises ValueError: For a contradictory source, worker role, target or original command.
    """
    if not arn.startswith(BUILD) or str(UUID(arn[len(BUILD):]))!=arn[len(BUILD):]:
        raise ValueError("Unexpected worker")
    cb=aws.client("codebuild")
    b,=cb.batch_get_builds(ids=[arn])["builds"]
    installed,=cb.batch_get_projects(names=[PROJECT])["projects"]
    env={x["name"]:x["value"] for x in b["environment"]["environmentVariables"]}
    if b["buildStatus"]!="SUCCEEDED" or env.get("HEIMDALL_TASK")!="staging-preflight":
        return None
    defaults={x["name"]:x["value"] for x in installed["environment"]["environmentVariables"]}
    revision=defaults["HEIMDALL_REVISION"]
    if (env["HEIMDALL_REVISION"]!=revision or b["source"]!=installed["source"] or b["serviceRole"]!=installed["serviceRole"]
            or b["logs"]["groupName"]!=GROUP or b["logs"]["streamName"]!=arn[len(BUILD):]):
        raise ValueError("Worker differs from installed preflight")
    lines=_logs(aws.client("logs"),arn[len(BUILD):])
    if any(line.startswith("Verified archived CI journey ") for line in lines):
        return None
    label,command=witnessed_release(lines,env["HEIMDALL_EVENT_ID"],revision)
    run=int(label.removeprefix("qual-ci-"))
    job=original_delivery(run,_job(f"runs/{run}"),_job(f"runs/{run}/jobs")["jobs"])
    result=aws.client("ssm").get_command_invocation(CommandId=command,InstanceId=INSTANCE)
    lines=result["StandardOutputContent"].splitlines()
    if (result["Status"]!="Success" or result["DocumentName"]!="MimirQualificationJourney"
            or lines.count("private staged sign-in and dashboard passed")!=2 or EXPECTED_IMAGE not in lines
            or f"{EXPECTED_REVISION} {EXPECTED_DATABASE}" not in lines):
        raise ValueError("Original AWS journey no longer verifies")
    return dict(label=label,run=run,job=job,command=command,environment=STAGE,instance=INSTANCE,image=EXPECTED_IMAGE,
                source=EXPECTED_REVISION,database=EXPECTED_DATABASE,journeys=2,preflight=arn,worker_revision=revision,
                finished=result["ExecutionEndDateTime"],recorded=datetime.now(UTC).isoformat())


def handler(event: dict, context: object) -> dict:
    """Conditionally retain one independent certificate per protected CI release.

    :param event: Native successful CodeBuild event.
    :param context: Lambda runtime.
    :return: Unchanged, retained or not applicable.
    """
    arn=event["detail"]["build-id"]
    if (event.get("source")!="aws.codebuild" or event.get("account")!="411113550285" or event.get("region")!="us-east-1"
            or event.get("resources")!=[arn] or event["detail"].get("build-status")!="SUCCEEDED"):
        raise ValueError("Unexpected CodeBuild signal")
    aws=boto3.Session(region_name="us-east-1")
    cert=certificate(aws,arn)
    if cert is None:
        return {"state":"inapplicable"}
    s3=aws.client("s3")
    key=f"delivery/verified/{cert['environment']}/{cert['label']}.json"
    try:
        stored=s3.put_object(Bucket=BUCKET,Key=key,Body=json.dumps(cert).encode(),ContentType="application/json",IfNoneMatch="*")
    except ClientError as exc:
        if exc.response["Error"]["Code"]!="PreconditionFailed":
            raise
        stored=s3.get_object(Bucket=BUCKET,Key=key)
        previous=json.loads(stored["Body"].read())
        if any(previous[k]!=cert[k] for k in cert if k not in {"preflight","worker_revision","recorded"}):
            raise ValueError("Conflicting release certificate")
    return {"state":"verified","key":key,"version":stored["VersionId"]}
