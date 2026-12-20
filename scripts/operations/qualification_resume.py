"""Admit resumption only within the same alarm period after a cloud prerequisite changes."""
import json
from datetime import datetime
from uuid import UUID

ALARM = "mimir-qualification-healthy-hosts"


def admit_resume(execution: dict, alarm: dict, restored_at: datetime) -> str:
    """Verify the interrupted episode against current provider state.

    :param execution: Original Standard state machine execution.
    :param alarm: Current provider readback of the private alarm.
    :param restored_at: Provider timestamp for the repaired prerequisite.
    :return: The original event UUID, for example the execution's name.
    :raises ValueError: For a stale, healthy, unrelated or unqualified execution.
    """
    incident = json.loads(execution["input"])
    if set(incident) != {"event", "state", "transition"}:
        raise ValueError("Interrupted incident has no bound alarm transition")
    event = str(UUID(incident["event"]))
    if (execution.get("name") != event or execution.get("status") not in {"FAILED", "ABORTED", "TIMED_OUT"}
            or execution.get("redriveStatus") != "REDRIVABLE" or execution.get("redriveCount", 0) != 0):
        raise ValueError("Original incident is ineligible for a bounded redrive")
    if (alarm.get("AlarmName") != ALARM or alarm.get("StateValue") != "ALARM" or incident["state"] != "ALARM"
            or datetime.fromisoformat(incident["transition"]) != alarm.get("StateTransitionedTimestamp")):
        raise ValueError("Original staging alarm period has ended")
    if restored_at.tzinfo is None or restored_at <= execution["stopDate"]:
        raise ValueError("No newer cloud recovery prerequisite")
    return event


def handler(event: dict, context: object) -> dict:
    """Revisit interrupted incidents after a deployed worker correction.

    :param event: Tick from the dedicated cloud schedule.
    :param context: Lambda invocation context.
    :return: Original execution ARNs resumed during this tick.
    :raises ValueError: If the expected alarm or worker stack cannot be established.
    """
    import boto3

    aws = boto3.Session(region_name="us-east-1")
    alarm, = aws.client("cloudwatch").describe_alarms(AlarmNames=[ALARM])["MetricAlarms"]
    if alarm["StateValue"] != "ALARM":
        return {"state": "no-active-alarm"}
    stack, = aws.client("cloudformation").describe_stacks(StackName="MimirHeimdallCloudRuntime")["Stacks"]
    if stack["StackStatus"] != "UPDATE_COMPLETE":
        return {"state": "runtime-update-pending"}
    versions = aws.client("secretsmanager").list_secret_version_ids(SecretId="/mimir/heimdall/github-installation")["Versions"]
    current, = [version for version in versions if "AWSCURRENT" in version["VersionStages"]]
    changed = max(current["CreatedDate"], stack["LastUpdatedTime"])
    client = aws.client("stepfunctions")
    machine = "arn:aws:states:us-east-1:411113550285:stateMachine:MimirHeimdallStageIncident"
    resumed = []
    pages = client.get_paginator("list_executions").paginate(stateMachineArn=machine)
    for page in pages:
        for row in page["executions"]:
            if row["startDate"] < alarm["StateTransitionedTimestamp"]:
                return {"resumed": resumed}
            if row["status"] in {"FAILED", "ABORTED", "TIMED_OUT"}:
                arn = row["executionArn"]
                if _resume(client, arn, alarm, changed):
                    resumed.append(arn)
    return {"resumed": resumed}


def _resume(client, arn: str, alarm: dict, changed: datetime) -> bool:
    """Restart the provider's original task once, preserving its history and fallback."""
    from uuid import NAMESPACE_URL, uuid5

    execution = client.describe_execution(executionArn=arn)
    try:
        admit_resume(execution, alarm, changed)
    except ValueError as error:
        print("Retained original incident", arn, str(error))
        return False
    client.redrive_execution(executionArn=arn, clientToken=str(uuid5(NAMESPACE_URL, arn + "/resume")))
    print("Resumed original incident for live authority verification", arn, changed.isoformat())
    return True
