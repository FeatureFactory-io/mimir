"""Read Mimir staging coverage and durably reconcile its SNS/SQS receipts."""

from __future__ import annotations

import argparse
import json
import sqlite3
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.request import urlopen

import boto3

from .monitoring_group import DRILL, DRILL_APP
from .pos.catalog import accepted

REGION = "us-east-1"
ACCOUNT = "411113550285"
TOPIC = f"arn:aws:sns:{REGION}:{ACCOUNT}:mimir-staging-operations"
SLOTS = {"mimir-prod", "mimir-idle"}
STATE_DIR = Path.home() / ".local/state/mimir-staging-operations"


def staging_target(environments: list[dict], slot: str) -> dict:
    """Resolve exactly two EB slots and fail closed on a role swap.

    :param environments: Non-deleted environments returned by EB.
    :param slot: Physical slot in the qualification record.
    :return: Non-serving environment.
    :raises ValueError: If the role cannot be resolved or changed.
    """
    slots = {env["EnvironmentName"]: env for env in environments}
    serving = [
        e for e in environments if e.get("CNAME", "").startswith("mimir-prod.eba-")
    ]
    if slots.keys() != SLOTS or len(serving) != 1 or slot not in SLOTS:
        raise ValueError("Cannot establish the serving role from the EB control plane")
    if serving[0]["EnvironmentName"] == slot:
        raise ValueError(
            "The staging binding now has the serving role; requalification required"
        )
    return slots[slot]


def parse_notice(body: str, slot: str | None) -> dict[str, str]:
    """Allow notifications from the bound topic for the configured staging alarm."""
    envelope = json.loads(body)
    if envelope.get("TopicArn") != TOPIC or envelope.get("Type") != "Notification":
        raise ValueError("Dropped claim for unexpected SNS source")
    alarm = json.loads(envelope["Message"])
    name, state, timestamp = (
        alarm[k] for k in ("AlarmName", "NewStateValue", "StateChangeTime")
    )
    if name not in {
        *(
            f"mimir-staging-{target}-{suffix}"
            for target in (SLOTS if slot is None else (slot,))
            for suffix in ("http-5xx", "watcher")
        ),
        "mimir-staging-pos-qualification-disk",
        "mimir-staging-pos-qualification-telemetry",
        DRILL,
        DRILL_APP,
        *accepted("Staging"),
    } or state not in {
        "OK",
        "ALARM",
        "INSUFFICIENT_DATA",
    }:
        raise ValueError("Unexpected alarm or state for staging binding")
    datetime.fromisoformat(timestamp)
    return {
        "key": f"{name}/{timestamp}/{state}",
        "alarm": name,
        "state": state,
        "observed_at": timestamp,
        "previous_state": alarm.get("OldStateValue", ""),
        "sns_id": envelope["MessageId"],
    }


class AlarmLedger:
    """Retain receipts until the responder has reported their disposition."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        self.connection = connection
        self.connection.execute(
            "CREATE TABLE IF NOT EXISTS notices "
            "(event_key TEXT PRIMARY KEY, body TEXT NOT NULL, acknowledged TEXT)"
        )
        self.connection.execute(
            "CREATE TABLE IF NOT EXISTS heartbeat "
            "(slot TEXT PRIMARY KEY, checked_at TEXT, revision TEXT)"
        )

    def record(self, notice: dict[str, str]) -> None:
        """Persist the event before deleting its transport message; replays are safe."""
        with self.connection:
            self.connection.execute(
                "INSERT OR IGNORE INTO notices VALUES (?, ?, NULL)",
                (notice["key"], json.dumps(notice)),
            )

    def pending(self) -> list[dict]:
        """Return outstanding episodes in receipt order for chat notification."""
        return [
            json.loads(row[0])
            for row in self.connection.execute(
                "SELECT body FROM notices WHERE acknowledged IS NULL ORDER BY rowid"
            )
        ]

    def acknowledge(self, key: str) -> None:
        """Record the responder acknowledgement after its evidence is published."""
        with self.connection:
            result = self.connection.execute(
                "UPDATE notices SET acknowledged=COALESCE(acknowledged, ?) "
                "WHERE event_key=?",
                (datetime.now(UTC).isoformat(), key),
            )
            if result.rowcount != 1:
                raise ValueError("Unknown alarm episode")

    def beat(self, slot: str, revision: str) -> None:
        """Record successful progress for an independent heartbeat check."""
        with self.connection:
            self.connection.execute(
                "INSERT OR REPLACE INTO heartbeat VALUES (?,?,?)",
                (slot, datetime.now(UTC).isoformat(), revision),
            )


def collect_receipts(sqs: Any, ledger: AlarmLedger, slot: str) -> None:
    """Read and acknowledge only the designated staging queue, with bounded work."""
    drain_queue(
        sqs, ledger, "mimir-staging-operations", lambda body: parse_notice(body, slot)
    )


def drain_queue(
    sqs: Any, ledger: AlarmLedger, queue_name: str, parse: Callable[[str], dict]
) -> None:
    """Commit each verified receipt before acknowledging its transport message."""
    queue = sqs.get_queue_url(QueueName=queue_name, QueueOwnerAWSAccountId=ACCOUNT)[
        "QueueUrl"
    ]
    for _ in range(10):
        messages = sqs.receive_message(
            QueueUrl=queue,
            WaitTimeSeconds=1,
            MaxNumberOfMessages=10,
            VisibilityTimeout=30,
        ).get("Messages", [])
        if not messages:
            break
        for message in messages:
            ledger.record(parse(message["Body"]))
            sqs.delete_message(QueueUrl=queue, ReceiptHandle=message["ReceiptHandle"])


def poll(ledger: AlarmLedger, slot: str, expected_revision: str) -> dict:
    """Check physical binding, release and database health before touching intake."""
    session = boto3.Session(region_name=REGION)
    if session.client("sts").get_caller_identity()["Account"] != ACCOUNT:
        raise ValueError("Unexpected AWS account")
    envs = session.client("elasticbeanstalk").describe_environments(
        ApplicationName="mimir"
    )["Environments"]
    target = staging_target(envs, slot)
    with urlopen(f"http://{target['CNAME']}/health/", timeout=10) as response:
        health = json.load(response)
    if (
        health.get("revision") != expected_revision
        or health.get("checks", {}).get("database") != "ok"
    ):
        raise ValueError(
            "Staging revision or database health differs from qualification"
        )
    collect_receipts(session.client("sqs"), ledger, slot)
    session.client("cloudwatch").put_metric_data(
        Namespace="Mimir/Staging",
        MetricData=[
            {
                "MetricName": "WatcherHeartbeat",
                "Dimensions": [{"Name": "PhysicalSlot", "Value": slot}],
                "Value": 1,
                "Unit": "Count",
            }
        ],
    )
    ledger.beat(slot, expected_revision)
    return {
        "slot": slot,
        "revision": expected_revision,
        "health": health["status"],
        "checked_at": datetime.now(UTC).isoformat(),
        "pending": ledger.pending(),
    }


def main() -> None:
    """Run one poll or acknowledge a previously reported episode."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--slot", choices=sorted(SLOTS), required=True)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--ack", help="Previously reported local episode key")
    args = parser.parse_args()
    if not args.ack:
        from .install_event_watcher import use_workload_identity

        use_workload_identity()
    STATE_DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
    with sqlite3.connect(STATE_DIR / "watch.sqlite3", timeout=15) as connection:
        ledger = AlarmLedger(connection)
        if args.ack:
            ledger.acknowledge(args.ack)
        else:
            print(json.dumps(poll(ledger, args.slot, args.revision)))


if __name__ == "__main__":
    main()
