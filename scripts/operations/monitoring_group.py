"""Retain raw monitoring-plane transitions independently of grouped owner paging."""

import json
import sqlite3
import time
from datetime import datetime

RAW_TOPIC = "arn:aws:sns:us-east-1:411113550285:mimir-monitoring-receipts"
GROUP = "mimir-production-monitoring-coverage"
DRILL = "mimir-staging-qualification-monitoring-coverage"
DRILL_APP = "mimir-staging-qualification-standalone-app"
STAGING_FIXTURES = {
    "mimir-staging-qualification-monitor-a",
    "mimir-staging-qualification-monitor-b",
}
MEMBERS = {
    "mimir-production-event-runner",
    "mimir-production-watcher",
    "mimir-production-pos-telemetry",
    "mimir-staging-pos-telemetry",
    "mimir-staging-mimir-prod-watcher",
    "mimir-staging-mimir-idle-watcher",
}


def raw_receipt(body: str) -> tuple[str, str, str, str, str] | None:
    """Validate an original monitoring envelope independently of the ledger backend."""
    envelope = json.loads(body)
    if not isinstance(envelope, dict):
        raise ValueError("Invalid event envelope")
    if envelope.get("TopicArn") != RAW_TOPIC:
        return None
    if envelope.get("Type") != "Notification":
        raise ValueError("Unexpected monitoring receipt type")
    alarm = json.loads(envelope["Message"])
    name, state, stamp = (
        alarm[k] for k in ("AlarmName", "NewStateValue", "StateChangeTime")
    )
    if name not in MEMBERS | STAGING_FIXTURES or state not in {
        "OK",
        "ALARM",
        "INSUFFICIENT_DATA",
    }:
        raise ValueError("Unexpected monitoring receipt")
    datetime.fromisoformat(stamp)
    return envelope["MessageId"], name, state, stamp, body


def archive(db: sqlite3.Connection, body: str) -> bool:
    """Commit the original SNS envelope once before the listener releases SQS."""
    receipt = raw_receipt(body)
    if receipt is None:
        return False
    with db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS monitoring_receipts (sns_id TEXT PRIMARY KEY,"
            "alarm TEXT NOT NULL,state TEXT NOT NULL,changed TEXT NOT NULL,envelope TEXT NOT NULL)"
        )
        db.execute(
            "INSERT OR IGNORE INTO monitoring_receipts VALUES(?,?,?,?,?)",
            receipt,
        )
    return True


def local_receipt(
    db: sqlite3.Connection, source: str, state: str, evidence: str
) -> None:
    """Record a local observer symptom and leave owner notification to the AWS composite."""
    db.execute(
        "CREATE TABLE IF NOT EXISTS monitoring_local (id INTEGER PRIMARY KEY, "
        "received REAL NOT NULL,source TEXT NOT NULL,state TEXT NOT NULL,evidence TEXT NOT NULL)"
    )
    db.execute(
        "INSERT INTO monitoring_local(received,source,state,evidence) VALUES(?,?,?,?)",
        (time.time(), source, state, evidence),
    )


def owner_update(key: str, previous: str) -> str:
    """Render exactly one grouped page for the opening and final recovery transitions."""
    name, stamp, state = key.split("/")
    if name not in {GROUP, DRILL}:
        raise ValueError("Unexpected grouped alarm")
    scope = "Staging qualification" if name == DRILL else "Mimir monitoring"
    if state == "ALARM":
        return f"{scope} coverage incident at {stamp}. At least one monitoring check is in ALARM. Source transitions are retained in the monitoring receipt ledger."
    if state == "OK" and previous == "ALARM":
        return f"{scope} coverage recovered at {stamp}. CloudWatch evaluated all grouped monitoring checks clear of ALARM."
    return ""


def fixture_report(
    db: sqlite3.Connection, key: str, checks: dict, revision: str
) -> dict:
    """Qualify the independent synthetic alert from its exact SNS receipt and live staging journey."""
    alarm, stamp, state = key.split("/")
    row = db.execute(
        "SELECT body,acknowledged FROM notices WHERE event_key=?", (key,)
    ).fetchone()
    if alarm != DRILL_APP or state not in {"ALARM", "OK"} or row is None:
        raise ValueError("Missing independent fixture receipt")
    if not (checks["ReadinessHealthy"] and checks["JourneyHealthy"]):
        raise ValueError("Independent staging journey failed")
    body = json.loads(row[0])
    update = f"Independent staging qualification alarm {state} at {stamp}. Staging {revision} passed readiness, database, home and sign-in."
    return {
        "evidence": update + " SNS " + body["sns_id"],
        "owner_update": "" if row[1] else update,
    }
