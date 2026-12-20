"""Accept CloudWatch transitions for private staging and retain one incident per event."""

import json
import os
from datetime import datetime
from uuid import UUID

import boto3

ALARM = "mimir-qualification-healthy-hosts"
ACCOUNT = "411113550285"
REGION = "us-east-1"
RESOURCE = f"arn:aws:cloudwatch:{REGION}:{ACCOUNT}:alarm:{ALARM}"


def normalize(event: dict) -> dict[str, str]:
    """Select trusted identifiers and discard external text before dispatch.

    :param event: Standard EventBridge CloudWatch state-change envelope.
    :return: Canonical event UUID and the alarm state, for example ALARM.
    :raises ValueError: On another account, region, source, resource or state.
    """
    expected = {"source": "aws.cloudwatch", "detail-type": "CloudWatch Alarm State Change",
                "account": ACCOUNT, "region": REGION, "resources": [RESOURCE]}
    if any(event.get(k) != v for k, v in expected.items()):
        raise ValueError("Unbound event source")
    detail = event.get("detail", {})
    state = detail.get("state", {}).get("value")
    if detail.get("alarmName") != ALARM or state not in {"ALARM", "OK", "INSUFFICIENT_DATA"}:
        raise ValueError("Unbound alarm transition")
    transition = datetime.fromisoformat(detail["state"]["timestamp"])
    if transition.tzinfo is None:
        raise ValueError("CloudWatch transition has no timezone")
    return {"event": str(UUID(event["id"])), "state": state, "transition": transition.isoformat()}


def handler(batch: dict, context: object) -> None:
    """Start a durable execution or reconcile delivery of an already accepted one.

    :param batch: SQS event containing one CloudWatch transition.
    :param context: AWS Lambda invocation context.
    :return: None when Step Functions has assumed custody of this incident.
    :raises ValueError: If a duplicate execution has different input.

    Example: Lambda invokes this handler from the qualification incident queue.
    """
    record, = batch["Records"]
    if record["eventSourceARN"] != f"arn:aws:sqs:{REGION}:{ACCOUNT}:mimir-qualification-incidents":
        raise ValueError("Unexpected intake queue")
    incident = normalize(json.loads(record["body"]))
    machine = os.environ["STATE_MACHINE"]
    client = boto3.client("stepfunctions")
    try:
        response = client.start_execution(stateMachineArn=machine, name=incident["event"],
                                          input=json.dumps(incident, sort_keys=True))
        print("Accepted", response["executionArn"])
    except client.exceptions.ExecutionAlreadyExists:
        arn = machine.replace(":stateMachine:", ":execution:") + ":" + incident["event"]
        existing = client.describe_execution(executionArn=arn)
        accepted = json.loads(existing["input"])
        legacy = {key: incident[key] for key in ("event", "state")}
        if accepted not in (incident, legacy):
            raise ValueError("Existing incident identity has different evidence")
        print("Existing incident", arn, existing["status"])
