"""Authorize the fixed hosted workflow to dispatch one private staging job in a qualified trial."""
import json
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

import boto3
from .drill_admission import active_trial, claim, read_record

Record = dict[str, Any]
HOST = "i-0e7f4671fcff0dffa"
DOCUMENT = "MimirPOS05ExerciseListener"
DIGEST = "e9d6423368964f7df39abf9745f618cce6299fae9e0d5e38b75b65aa9c5eb3a2"


def _healthy(aws: boto3.Session, now: datetime) -> None:
    names = ["mimir-qualification-healthy-hosts", "mimir-cloud-production-observer-heartbeat"]
    alarms = aws.client("cloudwatch").describe_alarms(AlarmNames=names)["MetricAlarms"]
    if len(alarms) != 2 or any(a["StateValue"] != "OK" for a in alarms):
        raise ValueError("Private staging or cloud observation coverage is degraded")
    observed = aws.client("logs").filter_log_events(logGroupName="/aws/lambda/mimir-cloud-production-observer",
        startTime=int((now - timedelta(minutes=8)).timestamp()*1000), filterPattern="{ $.state = * }")["events"]
    results = sorted((json.loads(x["message"]) for x in observed), key=lambda r: r["observed"])
    if not results or results[-1]["state"] != "healthy" or datetime.fromisoformat(results[-1]["observed"]) < now-timedelta(minutes=8):
        raise ValueError("Current public production journey has no healthy readback")


def _listener_admission(aws: boto3.Session) -> Record:
    result = aws.client("lambda").invoke(FunctionName="mimir-queued-staging-listener",
        Payload=b'{"check":"before-listener-exercise"}')
    if result.get("FunctionError"):
        raise ValueError("The protected listener admission check failed")
    return json.load(result["Payload"])


def _begin(aws: boto3.Session, arm: Record, pulse: str, driver: int) -> Record:
    s3 = aws.client("s3")
    trial = arm["trial"]
    prefix = f"drills/{trial}/driver/"
    result = _listener_admission(aws)
    if result["state"] != "certified-idle":
        return {"state": "waiting-for-idle-admission"}
    now = datetime.now(UTC)
    _healthy(aws, now)
    custody = {"trial": trial, "driver": driver, "inventory": result["inventory"], "pulse": pulse}
    if not claim(s3, prefix+"fault-claim.json", custody):
        return {"state": "original-driver-has-custody"}
    command = aws.client("ssm").send_command(DocumentName=DOCUMENT, DocumentVersion="1",
        DocumentHashType="Sha256", DocumentHash=DIGEST, InstanceIds=[HOST], Parameters={"Trial":[trial]},
        Comment="Offline enrolled listener exercise "+trial)["Command"]["CommandId"]
    if not claim(s3, prefix+"fault-command.json", custody | {"command": command}):
        raise ValueError("Original command receipt already recorded")
    return _finish(aws, arm, custody, command)


def _finish(aws: boto3.Session, arm: Record, custody: Record, command: str) -> Record:
    ssm = aws.client("ssm")
    ssm.get_waiter("command_executed").wait(CommandId=command, InstanceId=HOST,
        WaiterConfig={"Delay": 3, "MaxAttempts": 25})
    result = ssm.get_command_invocation(CommandId=command, InstanceId=HOST)
    trial = arm["trial"]
    if result["DocumentName"] != DOCUMENT or f"Listener fault active trial={trial} group=3 runner=110" not in result["StandardOutputContent"]:
        raise ValueError("The private host did not confirm the bounded listener fault")
    s3 = aws.client("s3")
    admitted = active_trial(s3,datetime.now(UTC))
    if not admitted or admitted[0]["trial"] != trial:
        raise ValueError("Trial lost its workstation-isolation evidence")
    if not claim(s3, f"drills/{trial}/driver/dispatch.json", custody | {"command":command}):
        return {"state":"dispatch-already-claimed"}
    return {"state":"dispatch","trial":trial}


def handler(event: Record, context: object) -> Record:
    """Accept a fixed GitHub-hosted driver request under the bounded AWS role.

    :param event: Admission or provider run receipt with the hosted driver's run ID.
    :param context: Lambda context for the cloud duty.
    :return: Idle, waiting or the single authorized dispatch and original run receipt.
    :raises ValueError: If authority, admission or custody differs.
    """
    driver = event.get("driver")
    if type(driver) is not int or driver <= 0 or event.get("action") not in {"status", "admit", "record"}:
        raise ValueError("Invalid hosted driver request")
    aws = boto3.Session(region_name="us-east-1")
    s3 = aws.client("s3")
    if event["action"] == "record":
        return _record(s3, event)
    admitted = active_trial(s3, datetime.now(UTC))
    if admitted is None:
        return {"state":"unarmed-or-outside-window"}
    if event["action"] == "status":
        return {"state": "refresh-inventory"}
    return _begin(aws, *admitted, driver)


def _record(s3, event: Record) -> Record:
    trial = str(UUID(event["trial"]))
    run = event["run"]
    if type(run) is not int or run <= 0:
        raise ValueError("Invalid protected run receipt")
    prefix = f"drills/{trial}/driver/"
    owner, _ = read_record(s3, prefix+"dispatch.json")
    if owner["driver"] != event["driver"] or owner["trial"] != trial:
        raise ValueError("Different hosted workflow owns this trial")
    receipt = {"trial":trial,"driver":owner["driver"],"run":run}
    if not claim(s3, prefix+"original-run.json", receipt):
        existing, _ = read_record(s3, prefix+"original-run.json")
        if existing != receipt:
            raise ValueError("A different original job is already recorded")
    return receipt
