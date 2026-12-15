from datetime import UTC

from scripts.operations.pos import host


def test_requests_exclude_synthetic_and_health_and_keep_bounded_routes():
    import json

    def line(second, msg, ref):
        return json.dumps(
            {
                "asctime": f"2026-12-15 21:00:0{second},000",
                "request_id": ref,
                "name": "mimir.middleware",
                "message": msg,
            }
        )

    rows = [
        line(0, "[REQUEST_START] GET /api/playbooks/123/ actor_id=x", "real"),
        line(1, "[REQUEST_END] GET /api/playbooks/123/ - Status: 503", "real"),
        line(1, "[REQUEST_END] GET /health/ - Status: 200", "x"),
        line(1, "[REQUEST_END] GET / - Status: 200", "heimdall-prod-123"),
    ]
    result = host.requests(rows, 0)
    assert result["requests"] == result["errors"] == 1
    assert result["latencies"] == {1000: 1}
    assert result["routes"] == {"api/playbooks/:id/5xx": 1}


def test_forecast_requires_growth_and_observation_interval():
    from scripts.operations.pos.collect import hours_left

    assert hours_left([(0, 1000), (3600, 900)], 900) == 9
    assert hours_left([(0, 900), (3600, 950)], 950) is None
    assert hours_left([(0, 1000), (10, 900)], 900) is None


def test_unpaired_completion_with_reused_id_on_different_route_is_counted_without_latency():
    import json

    def line(stamp, msg):
        return json.dumps(
            {
                "name": "mimir.middleware",
                "asctime": stamp,
                "request_id": "reused",
                "message": msg,
            }
        )

    rows = [
        line("2026-12-15 12:00:00,000", "[REQUEST_START] GET /first actor_id=x"),
        line("2026-12-15 12:00:01,000", "[REQUEST_END] GET /second - Status: 200"),
    ]
    result = host.requests(rows, 0)
    assert result["requests"] == result["unpaired"] == 1
    assert result["latencies"] == {}


def test_gunicorn_events_in_overlap_are_excluded():
    from datetime import datetime

    start = int(datetime(2026, 12, 15, 12, tzinfo=UTC).timestamp())
    result = host.requests(
        [
            "2026-12-15T11:59:59.000000000Z [CRITICAL] WORKER TIMEOUT",
            "2026-12-15T12:00:01.000000000Z [CRITICAL] WORKER TIMEOUT",
        ],
        start,
    )
    assert result["timeouts"] == 1


def test_database_with_empty_queue_keeps_last_success_and_usable_capacity():
    from scripts.operations.pos.collect import database_metrics

    result = database_metrics(
        {"limit": 80, "used": 20, "depth": 0, "age": 0, "last": 100, "active": 0}, 200
    )
    assert result["DBConnectionsUsedPct"] == 25
    assert result["GaldrLastReviewAgeSeconds"] == 100
    assert result["GaldrOldestPendingSeconds"] == 0


def test_paging_routes_match_exact_receiver_allowlists_and_missing_policy():
    from scripts.operations.pos.catalog import accepted
    from scripts.operations.pos.stack import template

    resources = template()["Resources"]
    for role in ("Production", "Staging"):
        paged = {
            r["Properties"]["AlarmName"]
            for k, r in resources.items()
            if k.startswith(role) and "AlarmActions" in r["Properties"]
        }
        assert paged == accepted(role)
        assert (
            resources[role + "Telemetry"]["Properties"]["TreatMissingData"]
            == "breaching"
        )
    assert resources["ProductionDbstorage"]["Properties"]["Namespace"] == "AWS/RDS"


def test_percentile_weights_request_counts_across_hosts():
    from scripts.operations.pos.collect import percentile

    assert percentile({5: 94, 100: 5, 1000: 1}) == 100


def test_route_normalization_with_tokens_and_arbitrary_paths_keeps_bounded_labels():
    assert (
        host.family("/auth/user/verify-email/customer-secret/")
        == "auth/user/verify-email"
    )
    assert host.family("/api/pips/123/?private=value") == "api/pips/:id"
    assert host.family("/unrecognized/customer") == "other"


def test_requests_at_window_boundary_are_counted_once_across_adjacent_windows():
    import json

    row = json.dumps(
        {
            "name": "mimir.middleware",
            "asctime": "1970-01-01 00:05:00,000",
            "request_id": "x",
            "message": "[REQUEST_END] GET / - Status: 200",
        }
    )
    assert host.requests([row], 0, 300)["requests"] == 0
    assert host.requests([row], 300, 600)["requests"] == 1


def test_role_with_missing_shared_db_still_publishes_observed_host(monkeypatch):
    from unittest.mock import MagicMock

    from scripts.operations.pos import collect

    window = MagicMock(role="Production")
    window.role = "Production"
    session = MagicMock()
    target = {"VersionLabel": "v-test-r1", "EnvironmentId": "e-test"}
    monkeypatch.setattr(collect, "inventory", lambda *_: (["i-test"], 1))
    monkeypatch.setattr(collect, "probe", lambda *_: {"ReadinessHealthy": 0})
    monkeypatch.setattr(collect, "verified_instance", lambda *_: {})
    monkeypatch.setattr(collect, "native", lambda *_: None)
    monkeypatch.setattr(
        collect,
        "remote",
        lambda *_: {
            "revision": "test",
            "workers": {"galdr_threads": 0},
            "db_error": True,
        },
    )
    assert collect.target_samples(session, window, target) == (False, 0, None)
    window.finish.assert_called_once()
    window.host.assert_called_once()


def test_staging_with_confirmed_zero_capacity_is_healthy_idle(monkeypatch):
    from unittest.mock import Mock

    from scripts.operations.pos import collect

    window = Mock()
    window.role = "Staging"
    monkeypatch.setattr(collect, "inventory", lambda *_: ([], 0))
    probe = Mock()
    monkeypatch.setattr(collect, "probe", probe)
    assert collect.target_samples(Mock(), window, {}) == (True, 0, None)
    window.emit.assert_called_once_with({"ExpectedActive": 0, "ObservedHosts": 0})
    probe.assert_not_called()


def test_production_with_zero_hosts_reports_lost_coverage(monkeypatch):
    from unittest.mock import MagicMock

    from scripts.operations.pos import collect

    window = MagicMock()
    window.role = "Production"
    monkeypatch.setattr(collect, "inventory", lambda *_: ([], 0))
    monkeypatch.setattr(collect, "probe", lambda *_: {"ReadinessHealthy": 0})
    target = {"VersionLabel": "v-test-r1", "EnvironmentId": "e-test"}
    assert collect.target_samples(MagicMock(), window, target) == (False, 0, None)
    window.emit.assert_any_call({"ExpectedActive": 1, "ObservedHosts": 0})


def test_verified_instance_with_stale_slot_tag_rejects_sample():
    from unittest.mock import Mock

    import pytest

    from scripts.operations.pos.provider import verified_instance

    ec2 = Mock()
    ec2.describe_instances.return_value = {
        "Reservations": [
            {
                "Instances": [
                    {
                        "InstanceId": "i-1",
                        "Tags": [
                            {
                                "Key": "elasticbeanstalk:environment-id",
                                "Value": "e-wrong",
                            }
                        ],
                    }
                ]
            }
        ]
    }
    with pytest.raises(ValueError, match="does not match"):
        verified_instance(
            ec2, "i-1", {"EnvironmentId": "e-1", "EnvironmentName": "mimir-prod"}
        )
