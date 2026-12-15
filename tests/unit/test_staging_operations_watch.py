"""Staging watchdog role, deduplication and acknowledgement guards."""

import json
import sqlite3

import pytest

from scripts.operations.staging_watch import AlarmLedger, parse_notice, staging_target


def test_staging_target_with_swapped_role_refuses_old_binding():
    envs = [
        {"EnvironmentName": "mimir-prod", "CNAME": "mimir-prod.eba-demo.example"},
        {"EnvironmentName": "mimir-idle", "CNAME": "mimir-idle.example"},
    ]
    with pytest.raises(ValueError, match="serving role"):
        staging_target(envs, "mimir-prod")


def test_alarm_ledger_with_replayed_notification_preserves_single_pending_episode():
    notice = {
        "AlarmName": "mimir-staging-mimir-prod-http-5xx",
        "NewStateValue": "ALARM",
        "StateChangeTime": "2026-12-15T19:40:00Z",
    }
    body = json.dumps(
        {
            "TopicArn": "arn:aws:sns:us-east-1:411113550285:mimir-staging-operations",
            "Type": "Notification",
            "Message": json.dumps(notice),
            "MessageId": "sender-id",
        }
    )
    with sqlite3.connect(":memory:") as connection:
        ledger = AlarmLedger(connection)
        for _ in range(2):
            ledger.record(parse_notice(body, "mimir-prod"))
        assert len(ledger.pending()) == 1
        ledger.acknowledge(ledger.pending()[0]["key"])
        assert not ledger.pending()
        ledger.record(parse_notice(body, "mimir-prod"))
        assert not ledger.pending()


def test_parse_notice_with_foreign_topic_rejects_message():
    with pytest.raises(ValueError, match="unexpected SNS"):
        parse_notice('{"TopicArn":"other"}', "mimir-prod")
