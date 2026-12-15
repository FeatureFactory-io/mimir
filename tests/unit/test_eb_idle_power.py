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
    import inspect
    from scripts.cutover.controller import Release

    body = inspect.getsource(Release.stage)
    assert body.index("self.host.power(") < body.index("self._attach_stage(")
    assert "host network" in (ROOT / "scripts" / "run-eb-backup.sh").read_text()


def test_promote_stops_new_idle_after_success() -> None:
    import inspect
    from scripts.cutover.controller import Release

    body = inspect.getsource(Release.finish)
    assert body.index('"released"') < body.index("self.host.power(")


def test_makefile_has_idle_power_targets() -> None:
    assert "idle-stop:" in MAKEFILE
    assert "idle-start:" in MAKEFILE
