"""Send one owner escalation and one verified recovery for the original offline drill."""
from datetime import UTC, datetime
import json
from typing import Any

import boto3
from botocore.exceptions import ClientError

from .drill_admission import active_trial, claim, read_record
from .qualification_alarm import normalize
from .replay_evidence import _has, _verified
from .stage_mail_proof import verify_after_replay
from .stage_owner_routing import MACHINE, owner_message

DELIVERY = "arn:aws:states:us-east-1:411113550285:stateMachine:MimirStagingOwnerDelivery"


def retained(states: Any, execution: str, signal: dict, interrupted: str) -> bool:
    """Corroborate the original failed build and committed fallback receipt from provider history.

    :param states: Step Functions service client.
    :param execution: Original normal staging incident execution.
    :param signal: Normalized provider alarm.
    :param interrupted: Independently identified original worker ARN.
    :return: Whether the original failed worker actually transferred fallback custody.
    """
    source = states.describe_execution(executionArn=execution)
    if json.loads(source["input"]) != signal or signal["state"] != "ALARM":
        raise ValueError("Staging incident input differs from the original alarm")
    history = states.get_paginator("get_execution_history").paginate(executionArn=execution)
    attempts = []
    failed = False
    for page in history:
        for event in page["events"]:
            if event["type"] == "TaskSubmitted":
                submitted = json.loads(event["taskSubmittedEventDetails"]["output"])
                if "Build" in submitted:
                    attempts.append(submitted["Build"]["Arn"])
            if event["type"] == "TaskFailed" and attempts == [interrupted]:
                failed = True
            state = event.get("stateExitedEventDetails", {})
            if state.get("name") != "RetainFailure":
                continue
            output = json.loads(state["output"])
            return (output["event"] == signal["event"] and output["state"] == "ALARM"
                    and failed and attempts == [interrupted] and bool(output["fallbackReceipt"]["MessageId"]))
    return False


def deliver(states: Any, s3: Any, prefix: str, message: dict) -> bool:
    """Resume the deterministic Standard execution and retain the provider message ID.

    :param states: US East Step Functions client.
    :param s3: Versioned operations bucket client.
    :param prefix: Original trial receipt prefix.
    :param message: Fixed provider-bound incident message.
    :return: Whether SES accepted this original phase.
    """
    payload = json.dumps(message, sort_keys=True)
    arn = DELIVERY.replace(":stateMachine:", ":execution:") + ":" + message["name"]
    try:
        result = states.start_execution(stateMachineArn=DELIVERY, name=message["name"], input=payload)
        if result["executionArn"] != arn:
            raise ValueError("Unexpected delivery execution")
    except ClientError as error:
        if error.response["Error"]["Code"] != "ExecutionAlreadyExists":
            raise
    sending = states.describe_execution(executionArn=arn)
    if sending["input"] != payload or sending["status"] not in {"RUNNING","SUCCEEDED"}:
        raise ValueError("Original delivery requires reconciliation")
    if sending["status"] == "RUNNING":
        return False
    message_id = json.loads(sending["output"])["MessageId"]
    claim(s3, prefix+message["phase"]+".json", {"execution":arn,"message_id":message_id,"event":message["event"]})
    return True


def handler(event: dict, context: object) -> dict:
    """Observe the admitted trial and progress the two incident-bound deliveries.

    :param event: Scheduled AWS wake.
    :param context: Lambda runtime.
    :return: Current owner delivery stage.
    """
    aws = boto3.Session(region_name="us-east-1")
    s3, states = aws.client("s3"), aws.client("stepfunctions")
    admitted = active_trial(s3, datetime.now(UTC))
    if not admitted:
        return {"state":"inactive"}
    arm, _ = admitted
    base = f"drills/{arm['trial']}/"
    if not _has(s3,base+"interruption/stop.json"):
        return {"state":"waiting-for-original"}
    stop, _ = read_record(s3, base+"interruption/stop.json")
    original = stop["event"]
    envelope, _ = read_record(s3, f"provider/staging/transitions/{original}.json")
    execution = MACHINE+original
    if not retained(states, execution, normalize(envelope), stop["build"]):
        return {"state":"awaiting-fallback-custody"}
    prefix = base+"owner/"
    if not deliver(states, s3, prefix, owner_message(original, execution, stop["build"], "escalated")):
        return {"state":"sending-escalation"}
    recovered = _verified(aws,s3,arm,stop)
    if recovered is None:
        return {"state":"awaiting-original-recovery"}
    accepted = deliver(states,s3,prefix,owner_message(original,execution,recovered[1]["recovered"],"recovered"))
    if not accepted:
        return {"state":"sending-recovery"}
    if not _has(s3,base+"replay/verified.json"):
        return {"state":"awaiting-replay"}
    verified = verify_after_replay(s3,base,original)
    return {"state":"verified" if verified else "awaiting-native-delivery"}
