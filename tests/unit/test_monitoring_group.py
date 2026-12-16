"""Monitoring symptoms share paging while source transitions are replayable."""

import json
import sqlite3

import pytest

from scripts.operations import events
from scripts.operations import monitoring_group as group


def envelope(name, state="ALARM"):
    return json.dumps(
        {
            "Type": "Notification",
            "TopicArn": group.RAW_TOPIC,
            "MessageId": "receipt-1",
            "Message": json.dumps(
                {
                    "AlarmName": name,
                    "NewStateValue": state,
                    "OldStateValue": "OK",
                    "StateChangeTime": "2026-12-16T16:30:00.000+0000",
                    "NewStateReason": "qualification",
                }
            ),
        }
    )


def test_raw_receipt_replay_is_idempotent_and_quiet():
    with sqlite3.connect(":memory:") as db:
        body = envelope("mimir-production-watcher")
        assert group.archive(db, body)
        assert group.archive(db, body)
        assert db.execute("select envelope from monitoring_receipts").fetchall() == [
            (body,)
        ]
        assert not db.execute(
            "select 1 from sqlite_master where name='events'"
        ).fetchall()


def test_application_alarm_on_raw_route_fails_closed():
    with sqlite3.connect(":memory:") as db, pytest.raises(ValueError):
        group.archive(db, envelope("mimir-production-edge-5xx"))


def test_application_and_group_owner_routes_both_reach_dispatch():
    from scripts.operations import production_watch as prod

    for name in (group.GROUP, "mimir-production-edge-5xx"):
        payload = json.loads(envelope(name))
        payload["TopicArn"] = prod.TOPIC
        assert events.decode(json.dumps(payload))[1] == "production"


def test_observer_outage_keeps_receipts_and_preserves_a_separate_application_incident():
    from scripts.operations.event_checks import record_check

    with sqlite3.connect(":memory:") as db:
        db.execute(events.SCHEMA)
        for state in ("failed", "observer-failed", "observer-failed", "ok"):
            record_check(db, "staging", state)
        assert db.execute("select kind from events order by received").fetchall() == [
            ("failure",),
            ("recovery",),
        ]
        assert db.execute(
            "select state from monitoring_local order by id"
        ).fetchall() == [("failure",), ("recovery",)]


def test_composite_only_pages_on_open_and_recovery():
    assert group.owner_update(group.GROUP + "/stamp/OK", "INSUFFICIENT_DATA") == ""
    assert "incident" in group.owner_update(group.GROUP + "/stamp/ALARM", "OK")
    assert "recovered" in group.owner_update(group.GROUP + "/stamp/OK", "ALARM")


def test_fixture_and_standing_routes_leave_application_paging_independent():
    from scripts.operations import monitoring_group_drill as drill
    from scripts.operations.pos.stack import template
    from scripts.operations.production_watch import TOPIC as prod_topic
    from scripts.operations.staging_watch import TOPIC

    for name in group.STAGING_FIXTURES:
        args = drill.alarm_args(name, "q", True)
        assert args["AlarmActions"] == args["OKActions"] == [group.RAW_TOPIC]
    for args in (
        drill.alarm_args(group.DRILL_APP, "q", True),
        drill.composite_args("q", True),
    ):
        assert args["AlarmActions"] == args["OKActions"] == [TOPIC]
    resources = template()["Resources"]
    for role, topic in (("Staging", TOPIC), ("Production", prod_topic)):
        for suffix, expected in (
            ("Telemetry", group.RAW_TOPIC),
            ("Disk", topic),
            ("Publicjourney", topic),
        ):
            p = resources[role + suffix]["Properties"]
            assert p["AlarmActions"] == p["OKActions"] == [expected]


def test_group_report_keeps_investigation_and_does_not_send_initial_ok(
    tmp_path, monkeypatch
):
    from scripts.operations import production_watch as prod
    from scripts.operations import staging_watch as stage

    monkeypatch.setattr(prod, "STATE", tmp_path)
    payload = json.loads(envelope(group.GROUP, "OK"))
    payload["TopicArn"] = prod.TOPIC
    body = json.loads(payload["Message"])
    body["OldStateValue"] = "INSUFFICIENT_DATA"
    payload["Message"] = json.dumps(body)
    receipt = prod.notice(json.dumps(payload))
    with sqlite3.connect(tmp_path / "watch.sqlite3") as db:
        stage.AlarmLedger(db).record(receipt)
    result = events.grouped_report(
        "production",
        receipt["key"],
        {"evidence": "probe passed", "owner_update": "premature recovery"},
    )
    assert result == {"evidence": "probe passed", "owner_update": ""}


def test_standalone_fixture_report_requires_its_receipt_and_healthy_journey(tmp_path):
    from scripts.operations.staging_watch import AlarmLedger

    key = group.DRILL_APP + "/2026-12-16T16:35:35.248+0000/OK"
    with sqlite3.connect(tmp_path / "watch.sqlite3") as db:
        ledger = AlarmLedger(db)
        with pytest.raises(ValueError):
            group.fixture_report(
                db, key, {"ReadinessHealthy": 1, "JourneyHealthy": 1}, "v-test"
            )
        ledger.record(
            {
                "key": key,
                "state": "OK",
                "alarm": group.DRILL_APP,
                "observed_at": key.split("/")[1],
                "sns_id": "fixture-sns",
            }
        )
        with pytest.raises(ValueError):
            group.fixture_report(
                db, key, {"ReadinessHealthy": 0, "JourneyHealthy": 1}, "v-test"
            )
        report = group.fixture_report(
            db, key, {"ReadinessHealthy": 1, "JourneyHealthy": 1}, "v-test"
        )
        assert (
            "v-test" in report["owner_update"] and "fixture-sns" in report["evidence"]
        )
