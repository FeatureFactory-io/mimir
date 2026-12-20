"""Investigate an original production alarm against its own ordered provider history."""

from datetime import UTC, datetime, timedelta
from hashlib import sha256
import json
from typing import Any
from collections.abc import Callable

import boto3
from boto3.dynamodb.conditions import Key
from botocore.exceptions import BotoCoreError, ClientError

from .production_watch import ALARMS
from .monitoring_group import GROUP

BUCKET = "mimir-heimdall-operations-411113550285-us-east-1"
OBSERVATIONS = "/aws/lambda/mimir-cloud-production-observer"


def disposition(original: str, history: list[dict]) -> dict:
    """Match the exact native transition, pairing only adjacent corroborated ALARM and OK states.

    :param original: Original validated ledger key.
    :param history: Complete provider records for the alarm in the investigation interval.
    :return: The original state and provider evidence. Application recovery is separately verified.
    :raises ValueError: When native history does not uniquely match the original wake.
    """
    name, stamp, state = original.split("/")
    ordered = sorted(
        (r for r in history if r["AlarmName"] == name), key=lambda r: r["Timestamp"]
    )
    states = [json.loads(r["HistoryData"]) for r in ordered]
    (pos,) = [
        i
        for i, r in enumerate(ordered)
        if r["Timestamp"] == datetime.fromisoformat(stamp)
        and states[i]["newState"]["stateValue"] == state
    ]
    result = dict(
        original=original,
        previous=states[pos]["oldState"]["stateValue"],
        native=states[pos]["newState"],
    )
    opening = pos if state == "ALARM" else pos - 1
    if state == "INSUFFICIENT_DATA":
        return result | {"episode_state": "coverage-unknown"}
    if state == "OK" and result["previous"] != "ALARM":
        return result | {"episode_state": "baseline"}
    if opening < 0 or states[opening]["newState"]["stateValue"] != "ALARM":
        return result | {"episode_state": "missing-opening"}
    result["opening"] = ordered[opening]["Timestamp"].astimezone(UTC).isoformat()
    result["alarm_evidence"] = states[opening]["newState"]
    if opening + 1 == len(ordered):
        return result | {"episode_state": "alarm-open"}
    following = states[opening + 1]
    if (following["oldState"]["stateValue"], following["newState"]["stateValue"]) != (
        "ALARM",
        "OK",
    ):
        return result | {"episode_state": "coverage-unknown"}
    return result | {
        "episode_state": "alarm-cleared",
        "clearing": ordered[opening + 1]["Timestamp"].astimezone(UTC).isoformat(),
        "clearing_evidence": following["newState"],
    }


def journey(logs: Any, start: datetime, end: datetime) -> dict | None:
    """Read the first actual independent production observation inside a specified time window."""
    if end <= start:
        return None
    pages = logs.get_paginator("filter_log_events").paginate(
        logGroupName=OBSERVATIONS,
        startTime=int(start.timestamp() * 1000),
        endTime=int(end.timestamp() * 1000),
        filterPattern="{ $.state = * }",
    )
    rows = [json.loads(r["message"]) for page in pages for r in page["events"]]
    rows = [r for r in rows if start <= datetime.fromisoformat(r["observed"]) <= end]
    if not rows:
        return None
    first = min(rows, key=lambda r: r["observed"])
    return {
        k: first[k]
        for k in ("event", "request", "observed", "state", "journey")
        if k in first
    }


def investigate(aws: Any, original: str, now: datetime) -> dict:
    """Read full paginated native state changes and corroborate the immediate recovery window."""
    name, stamp, _ = original.split("/")
    if name not in ALARMS:
        raise ValueError("Unexpected production alarm")
    at = datetime.fromisoformat(stamp)
    args = dict(
        AlarmName=name,
        HistoryItemType="StateUpdate",
        StartDate=at - timedelta(days=30),
        EndDate=now,
    )
    if name == GROUP:
        args["AlarmTypes"] = ["CompositeAlarm"]
    pages = (
        aws.client("cloudwatch")
        .get_paginator("describe_alarm_history")
        .paginate(**args)
    )
    history = [row for page in pages for row in page["AlarmHistoryItems"]]
    result = disposition(original, history)
    if result.get("clearing"):
        cleared = datetime.fromisoformat(result["clearing"])
        result["post_alarm_journey"] = journey(
            aws.client("logs"), cleared, min(now, cleared + timedelta(minutes=15))
        )
    return result


def retain(store: Any, table: Any, result: dict) -> None:
    """Persist a versioned source investigation, preserving separate owner notification and completion."""
    body = json.dumps(result, sort_keys=True).encode()
    digest = sha256(body).hexdigest()
    case = sha256(result["original"].encode()).hexdigest()
    key = f"investigations/production/{case}/{digest}.json"
    try:
        saved = store.put_object(
            Bucket=BUCKET,
            Key=key,
            Body=body,
            ContentType="application/json",
            IfNoneMatch="*",
        )
    except ClientError as exc:
        if exc.response["Error"]["Code"] != "PreconditionFailed":
            raise
        saved = store.get_object(Bucket=BUCKET, Key=key)
        if saved["Body"].read() != body:
            raise ValueError("Original evidence differs at its content address")
    ref = {
        "key": key,
        "version": saved["VersionId"],
        "episode_state": result["episode_state"],
    }
    table.update_item(
        Key={"id": result["original"]},
        UpdateExpression="SET native_investigation=:ref",
        ConditionExpression="#k=:production AND #l=:urgent",
        ExpressionAttributeNames={"#k": "kind", "#l": "lane"},
        ExpressionAttributeValues={
            ":ref": ref,
            ":production": "production",
            ":urgent": "urgent",
        },
    )


def process_page(
    entries: list[dict], investigate_one: Callable[[str], None]
) -> list[str]:
    """Attempt every enrolled alarm, retaining failed originals for a visible batch failure."""
    failures = []
    for entry in entries:
        original = entry["id"]
        if original.partition("/")[0] in ALARMS:
            try:
                investigate_one(original)
            except (BotoCoreError, ClientError, ValueError, KeyError) as exc:
                failures.append(original)
                print(
                    json.dumps({"original": original, "failure": type(exc).__name__}),
                    flush=True,
                )
    return failures


def handler(event: dict, context: object) -> dict:
    """Correlate urgent signals without claiming delivery, application recovery or closure."""
    aws = boto3.Session(region_name="us-east-1")
    table = aws.resource("dynamodb").Table("mimir-heimdall-event-ledger")
    args = dict(IndexName="lane-due", KeyConditionExpression=Key("lane").eq("urgent"))
    now = datetime.now(UTC)
    failures = []
    investigated = []

    def inspect(original: str) -> None:
        row = table.get_item(Key={"id": original}, ConsistentRead=True).get("Item", {})
        if row.get("kind") == "production" and row.get("lane") == "urgent":
            retain(aws.client("s3"), table, investigate(aws, original, now))
            investigated.append(original)

    while True:
        page = table.query(**args)
        failures.extend(process_page(page["Items"], inspect))
        if "LastEvaluatedKey" not in page:
            break
        args["ExclusiveStartKey"] = page["LastEvaluatedKey"]
    if failures:
        raise RuntimeError(
            f"Evidence collection failed for {len(failures)} original alarms"
        )
    return {"investigated": investigated}
