"""The read-only investigator reports on the one incident thread it was given."""

from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import Mock

import pytest

from scripts.operations import incident_investigation as inv
from scripts.operations.github_bugs import CLOUD_ACTOR

CASE = "oan-alarm:" + "b" * 64
ENV = {
    "HEIMDALL_CASE": CASE,
    "HEIMDALL_ALARM": "mimir-production-edge-5xx",
    "HEIMDALL_ISSUE": "337",
}
REPORT = {
    "summary": "Ping @someone",
    "likely_cause": "cutover",
    "evidence": ["health 200"],
    "next_action": "watch",
    "confidence": "low",
    "customer_impact": "unconfirmed",
}


def test_parse_request_with_dispatched_values_returns_them():
    assert inv.parse_request(ENV) == (CASE, "mimir-production-edge-5xx", 337)


@pytest.mark.parametrize(
    "key,value",
    [("HEIMDALL_CASE", "x"), ("HEIMDALL_ALARM", "other"), ("HEIMDALL_ISSUE", "0")],
)
def test_parse_request_with_foreign_value_raises(key, value):
    with pytest.raises(ValueError):
        inv.parse_request({**ENV, key: value})


def test_collect_evidence_with_staging_alarm_skips_production_probe():
    aws, probe = Mock(), Mock()
    client = aws.client.return_value
    client.describe_alarms.return_value = {
        "MetricAlarms": [{"AlarmName": "mimir-staging-pos-telemetry", "StateValue": "ALARM"}],
        "CompositeAlarms": [],
    }
    client.describe_alarm_history.return_value = {"AlarmHistoryItems": []}
    client.describe_environments.return_value = {"Environments": []}
    found = inv.collect_evidence(
        aws, "mimir-staging-pos-telemetry", datetime.now(UTC), probe
    )
    assert found["environment"] == "staging"
    assert "public_health" not in found
    probe.assert_not_called()


def test_publish_with_new_report_comments_once_and_neutralizes_mentions():
    tracker = Mock()
    tracker._read.return_value = {"user": {"login": CLOUD_ACTOR}, "body": f"<!-- {CASE} -->"}
    tracker.pages.return_value = []
    inv.publish(tracker, 337, CASE, REPORT)
    number, body = tracker.comment.call_args.args
    assert number == 337
    assert "@someone" not in body
    assert body.endswith(f"<!-- {CASE}:investigation -->")


def test_publish_with_existing_report_does_not_repeat_it():
    tracker = Mock()
    tracker._read.return_value = {"user": {"login": CLOUD_ACTOR}, "body": f"<!-- {CASE} -->"}
    tracker.pages.return_value = [
        {"user": {"login": CLOUD_ACTOR}, "body": f"x <!-- {CASE}:investigation -->"}
    ]
    inv.publish(tracker, 337, CASE, REPORT)
    tracker.comment.assert_not_called()


def test_publish_with_unbound_issue_raises():
    tracker = Mock()
    tracker._read.return_value = {"user": {"login": "stranger"}, "body": ""}
    with pytest.raises(ValueError):
        inv.publish(tracker, 337, CASE, REPORT)


def test_investigator_stack_with_read_only_role_grants_no_recovery():
    template = Path("infra/operations/incident-investigator.yaml").read_text()
    for forbidden in ("ssm:SendCommand", "codebuild:StartBuild", "elasticbeanstalk:Update",
                      "MimirHeimdallQualificationRecovery", "dynamodb:"):
        assert forbidden not in template
    assert "--sandbox\", \"read-only\"" in Path(
        "scripts/operations/incident_investigation.py"
    ).read_text()


def _old_episode_aws():
    aws = Mock()
    client = aws.client.return_value
    client.describe_alarms.return_value = {
        "MetricAlarms": [{
            "AlarmName": "mimir-production-edge-5xx", "MetricName": "5xxErrorRate",
            "Namespace": "AWS/CloudFront", "Statistic": "Average", "Period": 60,
        }],
        "CompositeAlarms": [],
    }
    client.describe_alarm_history.return_value = {"AlarmHistoryItems": []}
    client.get_metric_statistics.return_value = {"Datapoints": []}
    client.describe_environments.return_value = {"Environments": []}
    return aws, client


def test_collect_evidence_with_old_episode_reads_around_the_opening(monkeypatch):
    monkeypatch.setattr(inv, "collect_logs", lambda *args: {})
    aws, client = _old_episode_aws()
    opened = datetime(2026, 12, 20, 12, 0, tzinfo=UTC)
    now = datetime(2026, 12, 25, 12, 0, tzinfo=UTC)
    found = inv.collect_evidence(
        aws, "mimir-production-edge-5xx", now, lambda: {}, opened=opened
    )
    history = client.describe_alarm_history.call_args.kwargs
    assert history["StartDate"] < opened < history["EndDate"] < now
    assert history["ScanBy"] == "TimestampAscending"
    windows = [c.kwargs for c in client.get_metric_statistics.call_args_list]
    assert any(w["StartTime"] < opened < w["EndTime"] < now for w in windows)
    assert any(w["EndTime"] == now for w in windows)
    assert found["opened"] == opened.isoformat()
    assert "opening_datapoints" in found


def test_parse_opening_with_naive_or_missing_time_raises():
    assert inv.parse_opening({"HEIMDALL_OPENED": "2026-12-20T12:00:00+00:00"}).year == 2026
    for env in ({}, {"HEIMDALL_OPENED": "2026-12-20T12:00:00"}):
        with pytest.raises(ValueError):
            inv.parse_opening(env)


def test_diagnose_outside_a_git_checkout_runs_codex_without_stdin(tmp_path, monkeypatch):
    for path in inv.BRIEFING:
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / path).write_text("brief")
    seen = {}

    def run(command, **kwargs):
        seen.update(command=command, kwargs=kwargs)
        Path(command[command.index("-o") + 1]).write_text("{}")

    monkeypatch.setattr(inv.subprocess, "run", run)
    assert inv.diagnose({}, tmp_path) == {}
    assert "--skip-git-repo-check" in seen["command"]
    assert seen["kwargs"]["stdin"] == inv.subprocess.DEVNULL


def test_publish_with_a_new_run_adds_a_report_and_repeats_of_that_run_do_not():
    tracker = Mock()
    tracker._read.return_value = {"user": {"login": CLOUD_ACTOR}, "body": f"<!-- {CASE} -->"}
    tracker.pages.return_value = [
        {"user": {"login": CLOUD_ACTOR}, "body": f"x <!-- {CASE}:investigation:run-1 -->"}
    ]
    inv.publish(tracker, 337, CASE, REPORT, "run-1")
    tracker.comment.assert_not_called()
    inv.publish(tracker, 337, CASE, REPORT, "run-2")
    assert tracker.comment.call_args.args[1].endswith(f"<!-- {CASE}:investigation:run-2 -->")
