import json
from scripts.operations.cloud_supervisor import queue_health, overall

NOW = 20_000


def test_queue_health_with_recent_work_and_completed_quiet_build_is_healthy():
    rows = [
        dict(id="issue:1", lane="ordinary", received=NOW - 1),
        dict(
            id="deployment:2",
            completed=NOW - 5000,
            report=json.dumps({"owner_update": ""}),
        ),
    ]
    assert queue_health(rows, NOW)["overdue_work"] == []


def test_queue_health_with_overdue_engineering_uses_original_wake_time():
    rows = [
        dict(id="issue:1", received=NOW - 2000),
        dict(id="case", lane="engineering", first_wake="issue:1"),
    ]
    assert queue_health(rows, NOW)["overdue_work"] == ["case"]


def test_queue_health_with_missing_source_and_unacknowledged_relay_stays_degraded():
    rows = [
        dict(id="case", lane="engineering", first_wake="missing"),
        dict(
            id="alarm",
            notified=NOW - 601,
            report=json.dumps({"owner_update": "Impact reported"}),
        ),
    ]
    result = queue_health(rows, NOW)
    assert result["unverified_age"] == ["case"] and result["pending_owner_receipt"] == [
        "alarm"
    ]


def test_queue_health_with_transport_receipt_for_same_relay_satisfies_delivery_check():
    row = dict(
        id="alarm",
        notified=NOW - 601,
        report='{"owner_update":"Impact"}',
        owner_delivery_receipt={"original": "alarm", "seen": NOW - 500},
    )
    assert queue_health([row], NOW)["pending_owner_receipt"] == []
    row["owner_delivery_receipt"]["original"] = "other"
    assert queue_health([row], NOW)["pending_owner_receipt"] == ["alarm"]


def test_overall_with_healthy_transport_but_worker_failure_is_degraded():
    queue = queue_health([], NOW)
    assert overall(queue, True, {"urgent": True, "ordinary": False}) is False
    assert overall(queue, False, {"urgent": True, "ordinary": True}) is False
    assert overall(queue, True, {"urgent": True, "ordinary": True}) is True
