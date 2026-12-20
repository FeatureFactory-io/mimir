"""Commission a missing delivery certificate using the normal cloud worker."""
from datetime import UTC, datetime
import json
import re
from uuid import NAMESPACE_URL, uuid5

import boto3
from botocore.exceptions import ClientError

BUCKET="mimir-heimdall-operations-411113550285-us-east-1"
STAGE="e-nqpq6zmmpb"
MACHINE="arn:aws:states:us-east-1:411113550285:stateMachine:MimirHeimdallStageIncident"
ALARM="mimir-qualification-healthy-hosts"


def label_to_certify(stage: dict) -> str | None:
    """Select the exact healthy, private, CI-owned runtime binding.

    :param stage: Current Elastic Beanstalk environment.
    :return: CI release label or None while updating or impaired.
    :raises ValueError: If the runtime ownership differs.
    """
    if (stage["EnvironmentId"],stage["ApplicationName"],stage["EnvironmentName"]) != (STAGE,"mimir-qualification","mimir-stage-qual"):
        raise ValueError("Incorrect private environment")
    label=stage["VersionLabel"]
    if stage["Status"]=="Ready" and stage["Health"]=="Green" and re.fullmatch("qual-ci-[1-9][0-9]*",label):
        return label
    return None


def handler(event: dict, context: object) -> dict:
    """Request an ordinary preflight while CI and SSM evidence is fresh.

    :param event: Cloud scheduler tick.
    :param context: Lambda invocation.
    :return: Current work disposition.
    """
    aws=boto3.Session(region_name="us-east-1")
    s3=aws.client("s3")
    arm=json.loads(s3.get_object(Bucket=BUCKET,Key="drills/active.json")["Body"].read())
    now=datetime.now(UTC)
    if arm.get("active") is True and now<=datetime.fromisoformat(arm["deadline"]):
        return {"state":"drill-owns-worker"}
    stage,=aws.client("elasticbeanstalk").describe_environments(EnvironmentIds=[STAGE])["Environments"]
    label=label_to_certify(stage)
    if not label:
        return {"state":"awaiting-healthy-release"}
    key=f"delivery/verified/{STAGE}/{label}.json"
    if any(x["Key"]==key for x in s3.list_objects_v2(Bucket=BUCKET,Prefix=key,MaxKeys=1).get("Contents",[])):
        return {"state":"already-certified","label":label}
    alarm,=aws.client("cloudwatch").describe_alarms(AlarmNames=[ALARM])["MetricAlarms"]
    if alarm["StateValue"]!="OK" or aws.client("stepfunctions").list_executions(stateMachineArn=MACHINE,statusFilter="RUNNING",maxResults=1)["executions"]:
        return {"state":"incident-owns-worker"}
    request=str(uuid5(NAMESPACE_URL,f"mimir/pos/release/{label}/{int(now.timestamp())//900}"))
    try:
        result=aws.client("codebuild").start_build(projectName="mimir-heimdall-worker",idempotencyToken=request,
            environmentVariablesOverride=[{"name":"HEIMDALL_TASK","type":"PLAINTEXT","value":"staging-preflight"},
                                          {"name":"HEIMDALL_EVENT_ID","type":"PLAINTEXT","value":request}])
    except ClientError as exc:
        if exc.response["Error"]["Code"]!="AccountLimitExceededException":
            raise
        return {"state":"worker-busy"}
    return {"state":"requested","label":label,"build":result["build"]["arn"]}
