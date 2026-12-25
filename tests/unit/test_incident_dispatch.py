"""Production and staging alarm episodes reach a read-only investigator exactly once."""

from datetime import UTC, datetime
from unittest.mock import Mock

import pytest
from botocore.exceptions import ClientError

from scripts.operations import oan_incident as oan

ROW = {
    "id": "oan-alarm:" + "a" * 64,
    "alarm": "mimir-production-service-health",
    "opening": "2026-12-20T12:00:00+00:00",
}


@pytest.mark.parametrize(
    "name,expected",
    [
        ("mimir-production-service-health", True),
        ("mimir-production-edge-5xx", True),
        ("mimir-staging-pos-telemetry", True),
        ("mimir-staging-mimir-prod-http-5xx", True),
        (oan.STAGE, True),
        ("mimir-staging-pos-capacity-warning", False),
        ("unrelated-alarm", False),
    ],
)
def test_tracked_with_alarm_name_selects_production_and_staging(name, expected):
    assert oan.tracked(name) is expected


@pytest.mark.parametrize(
    "alarm", ["mimir-production-service-health", "mimir-staging-pos-telemetry"]
)
def test_request_investigation_with_new_episode_starts_and_records_build(alarm):
    builds, table = Mock(), Mock()
    builds.start_build.return_value = {"build": {"id": "mimir-heimdall-investigator:1"}}
    assert oan.request_investigation(builds, table, {**ROW, "alarm": alarm}, 337)
    sent = builds.start_build.call_args.kwargs
    assert sent["projectName"] == "mimir-heimdall-investigator"
    values = {v["name"]: v["value"] for v in sent["environmentVariablesOverride"]}
    assert values == {
        "HEIMDALL_CASE": ROW["id"],
        "HEIMDALL_ALARM": alarm,
        "HEIMDALL_ISSUE": "337",
        "HEIMDALL_OPENED": ROW["opening"],
    }
    stored = table.update_item.call_args.kwargs["ExpressionAttributeValues"]
    assert stored == {":b": "mimir-heimdall-investigator:1"}


@pytest.mark.parametrize(
    "row", [{**ROW, "investigation": "old"}, {**ROW, "alarm": oan.STAGE}]
)
def test_request_investigation_with_owned_episode_starts_nothing(row):
    builds = Mock()
    assert not oan.request_investigation(builds, Mock(), row, 1)
    builds.start_build.assert_not_called()


@pytest.mark.parametrize("code", ["AccountLimitExceededException", "AccessDenied"])
def test_request_investigation_with_refused_start_leaves_episode_pending(code):
    builds, table = Mock(), Mock()
    builds.start_build.side_effect = ClientError({"Error": {"Code": code}}, "StartBuild")
    assert not oan.request_investigation(builds, table, ROW, 337)
    table.update_item.assert_not_called()


def test_opening_with_staging_alarm_names_staging_role():
    row = {"alarm": "mimir-staging-pos-telemetry", "opening": "2026-12-22T00:00:00+00:00"}
    body = oan.opening(row, {"AlarmRule": "x"}, datetime(2026, 12, 22, tzinfo=UTC))
    assert body.startswith("**isolated staging**")
