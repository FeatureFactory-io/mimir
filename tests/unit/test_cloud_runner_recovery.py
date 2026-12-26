"""Require fresh provider membership and the original protected staging job."""
from datetime import UTC, datetime, timedelta

import pytest

from scripts.operations import cloud_runner_recovery as recover


@pytest.fixture
def inventory():
    now = datetime(2026, 12, 19, 18, 3, tzinfo=UTC)
    return now, {"group":3,"repository":1067951860,"workflows":sorted(recover.WORKFLOWS),
                 "runner":{"id":110,"status":"offline","busy":False},"observed":now.isoformat(),
                 "issuer_run":50520550879}


def test_admit_worker_with_fresh_exact_offline_member_returns_original_id(inventory):
    now, data = inventory
    assert recover.admit_worker(data, now) == 110


@pytest.mark.parametrize("delta", [-1801, 31])
def test_admit_worker_with_expired_or_future_receipt_rejects(inventory, delta):
    now, data = inventory
    data["observed"] = (now + timedelta(seconds=delta)).isoformat()
    with pytest.raises(ValueError):
        recover.admit_worker(data, now)


@pytest.mark.parametrize("changes", [{"group":1},{"repository":2},{"workflows":[]},{"runner":None},
                                    {"runner":{"id":110,"busy":True,"status":"offline"}},
                                    {"runner":{"id":111,"busy":False,"status":"offline"}}])
def test_admit_worker_with_drift_or_unknown_member_rejects(inventory, changes):
    now, data = inventory
    with pytest.raises(ValueError):
        recover.admit_worker(data | changes, now)


def test_admit_job_with_unassigned_protected_private_job_preserves_id():
    run = {"id":42,"repository":{"id":1067951860},"event":"workflow_dispatch","head_sha":recover.QUAL_REVISION,
           "head_branch":"mimir-cutover-qual-2","path":".github/workflows/qualify-staging.yml","run_attempt":1}
    job = {"id":84,"run_id":42,"name":"deploy","status":"queued","labels":["mimir-cutover"],
           "runner_id":None,"conclusion":None}
    assert recover.admit_job(run, [job]) == (42, 84)
    for key, value in [("name","promote"),("status","completed"),("runner_id",9),("labels",["self-hosted"])]:
        with pytest.raises(ValueError):
            recover.admit_job(run, [job | {key:value}])


def test_listener_document_with_registered_worker_limits_action_to_start():
    import yaml
    from pathlib import Path

    path = Path(__file__).resolve().parents[2] / "infra/operations/private-listener.yaml"
    resource = yaml.safe_load(path.read_text())["Resources"]["Listener"]["Properties"]
    assert resource["Name"] == "MimirStartEnrolledCutoverListener"
    assert "parameters" not in resource["Content"]
    step, = resource["Content"]["mainSteps"]
    command, = step["inputs"]["runCommand"]
    assert "systemctl start mimir-cutover-listener.service" in command
    assert "systemctl restart" not in command
    assert "config.sh" not in command
    assert "i-0e7f4671fcff0dffa" in command
    assert "5cc7715d1d91cbbc225d797245c64de4d81501f0b52de59fead0cb3c2f503104" in command


def test_original_ticket_with_inventory_before_job_or_wrong_attempt_refuses(inventory):
    now, receipt = inventory
    run = {"id": 42, "event": "workflow_dispatch", "repository": {"id": 1067951860},
           "head_sha": recover.QUAL_REVISION, "head_branch": "mimir-cutover-qual-2",
           "path": ".github/workflows/qualify-staging.yml", "run_attempt": 1}
    job = {"id": 84, "name": "deploy", "run_id": 42, "status": "queued", "labels": ["mimir-cutover"],
           "runner_id": None, "conclusion": None, "created_at": now.isoformat()}
    token = recover.original_ticket(receipt, run, [job], now)
    assert recover.original_ticket(receipt, run, [job], now) == token
    with pytest.raises(ValueError):
        recover.original_ticket(receipt, run, [job | {"created_at": (now + timedelta(seconds=1)).isoformat()}], now)
    with pytest.raises(ValueError):
        recover.original_ticket(receipt, run | {"run_attempt": 2}, [job], now)


@pytest.mark.parametrize("state", ["queued", "in_progress", "waiting", "pending", "requested"])
def test_require_exclusive_delivery_with_other_private_release_refuses(state):
    from scripts.operations.queued_listener import require_exclusive_delivery
    with pytest.raises(ValueError):
        require_exclusive_delivery([{"id": 7, "status": state, "head_branch": "mimir-cutover-bcabc9bf"}], 42)


def test_require_exclusive_delivery_with_finished_or_unrelated_release_accepts():
    from scripts.operations.queued_listener import require_exclusive_delivery
    require_exclusive_delivery([{"id": 7, "status": "completed", "head_branch": "mimir-cutover-bcabc9bf"},
                                {"id": 8, "status": "queued", "head_branch": "main"}], 42)


def test_drill_admission_with_busy_or_changed_registered_runner_refuses(inventory):
    from scripts.operations.cloud_runner_recovery import admit_idle_listener
    now, data = inventory
    online = data | {"runner": {"id": 110, "busy": False, "status": "online"}}
    assert admit_idle_listener(online, now) == 110
    for changes in ({"busy": True}, {"id": 111}, {"status": "offline"}):
        with pytest.raises(ValueError):
            admit_idle_listener(online | {"runner": online["runner"] | changes}, now)
