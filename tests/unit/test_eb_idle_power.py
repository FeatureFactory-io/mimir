"""Contract tests for idle EB scale-to-zero wiring."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
POWER = (ROOT / "scripts" / "eb_idle_power.sh").read_text()
DEPLOY = (ROOT / "scripts" / "deploy-idle.sh").read_text()
PROMOTE = (ROOT / "scripts" / "promote-prod.sh").read_text()
MAKEFILE = (ROOT / "Makefile").read_text()


def test_power_script_never_stops_prod_cname() -> None:
    assert "CUTOVER_LIVE_CNAME" in POWER and "CUTOVER_IDLE_ID" in POWER
    assert "will not" in POWER
    assert "suspend-processes" in POWER
    assert "SingleInstance" in POWER
    assert "_idle_already_runnable" in POWER
    assert "_force_asg_one" in POWER
    assert "skipping ASG scale" in POWER


def test_deploy_idle_starts_before_backup() -> None:
    from unittest.mock import Mock
    from scripts.cutover.controller import Release

    release = Release.__new__(Release)
    events = Mock()
    release.host = events.host
    release.db = events.db
    release.db.stage = "postgresql://stage@host/parking"
    release.host.settings.return_value = {
        "DATABASE_URL": release.db.stage,
        "MIMIR_RELEASE_MODE": "staging",
        "MIMIR_GIT_REVISION": "park",
    }
    release._verify_denial = events.denial
    release.wake_idle({}, {"CNAME": "idle"}, "mimir")
    assert [c[0] for c in events.mock_calls] == [
        "host.settings",
        "host.power",
        "host.probe",
        "denial",
    ]
    assert "host network" in (ROOT / "scripts" / "run-eb-backup.sh").read_text()


def test_promote_stops_new_idle_after_success() -> None:
    from unittest.mock import Mock
    from scripts.cutover.controller import Release

    release = Release.__new__(Release)
    events = Mock()
    release.host, release.journal = events.host, events.journal
    release._verify_recovery_target = Mock(return_value=({}, {}, {}))
    release._reopen = events.reopen
    release.db = Mock(writer="postgresql://writer@host/mimir")
    release.journal.load.return_value = (
        "writes-may-be-open",
        {"fresh": "mimir_live_123", "revision": "r1"},
    )
    release.finish("exact-label")
    assert [c[0] for c in events.mock_calls] == [
        "journal.load",
        "host.bind",
        "host.probe",
        "reopen",
        "journal.save",
        "host.power",
    ]
    assert release.host.power.call_args.args[-1] == "stop"


def test_makefile_has_idle_power_targets() -> None:
    assert "idle-stop:" in MAKEFILE
    assert "idle-start:" in MAKEFILE
