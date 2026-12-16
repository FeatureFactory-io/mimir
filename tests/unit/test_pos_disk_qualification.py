"""Guards for the isolated POS staging disk exercise."""

import pytest

from scripts.operations.pos import disk_source as drill


def test_allocation_is_bounded_by_the_private_filesystem():
    assert drill.fill_bytes(15 * drill.MIB, 16 * drill.MIB) == 14 * drill.MIB
    with pytest.raises(ValueError):
        drill.fill_bytes(1024 * drill.MIB, 2048 * drill.MIB)


def test_sample_preserves_the_measurement_and_does_not_publish_target_pressure():
    sample = {"free": drill.MIB, "total": 16 * drill.MIB}
    assert drill.free_percent(sample) == 6.25
    with pytest.raises(ValueError):
        drill.free_percent({"free": 1, "total": 0})


@pytest.mark.parametrize(
    "free,total", [(-1, 10), (11, 10), (1, 0), (0, 16 * drill.MIB)]
)
def test_fill_bytes_with_invalid_or_exhausted_capacity_rejects_allocation(
    free: int, total: int
):
    with pytest.raises(ValueError):
        drill.fill_bytes(free, total)


def test_private_source_with_untrusted_identifier_rejects_before_path_access():
    from scripts.operations.pos.disk_source import run_phase

    with pytest.raises(ValueError):
        run_phase("../", "cleanup", dict)


def test_exercise_with_only_partial_capacity_recovery_rejects_the_result(monkeypatch):
    from scripts.operations.pos import disk_qualification

    baseline = {"uuid": "same", "timestamp": 1, "free": 900, "percent": 90}
    pressure = dict(baseline, free=60, percent=6)
    recovered = dict(baseline, free=200, percent=20)
    samples = iter((pressure, recovered))
    monkeypatch.setattr(disk_qualification, "remote", lambda *args: next(samples))
    monkeypatch.setattr(disk_qualification, "publish", lambda *args: None)
    monkeypatch.setattr(disk_qualification, "wait_state", lambda *args: None)
    with pytest.raises(ValueError, match="recover"):
        disk_qualification.exercise(None, None, "example", [], baseline)


def test_lock_with_an_active_operator_prevents_a_competing_alarm_run(tmp_path):
    from scripts.operations.pos.qualification_common import qualification_lock

    with (
        qualification_lock("disk", tmp_path),
        pytest.raises(RuntimeError, match="already running"),
        qualification_lock("disk", tmp_path),
    ):
        pytest.fail("Concurrent alarm run acquired the lock")
    with qualification_lock("disk", tmp_path):
        pass


def test_remove_alarm_with_another_run_dimension_preserves_the_other_alarm():
    from unittest.mock import Mock

    from scripts.operations.pos.qualification_common import dimensions_for, remove_alarm

    client = Mock()
    client.describe_alarms.return_value = {
        "MetricAlarms": [{"Dimensions": dimensions_for("other")}]
    }
    with pytest.raises(RuntimeError, match="ownership changed"):
        remove_alarm(
            client, "mimir-staging-pos-qualification-disk", dimensions_for("ours")
        )
    client.delete_alarms.assert_not_called()
