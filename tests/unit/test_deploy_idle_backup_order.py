"""The regular stage path verifies the serving archive before modifying the slot."""

from pathlib import Path
from unittest.mock import Mock
import pytest
from scripts.cutover.aws import Hosting
from scripts.cutover.controller import Release


def test_deploy_idle_runs_backup_before_update_environment(tmp_path):
    release = Release.__new__(Release)
    calls = Mock()
    release.db = calls.db
    release.host = calls.host
    release.db.stage = "postgresql://stage@local/unused"
    release._archive = calls.archive
    release._archive.return_value = (tmp_path / "source.dump", {"verified": True})
    data = {
        "source": "mimir",
        "stage": "mimir_stage_test",
        "revision": "rev",
        "image": "digest",
    }
    release._attach_stage("release", data, {}, {}, tmp_path / "bundle.zip")
    assert [call[0] for call in calls.mock_calls] == [
        "archive",
        "db.staging_clone",
        "host.migrate",
        "host.publish_bundle",
        "host.bind",
    ]
    assert data["stage_backup"] == {"verified": True}
    assert (
        "python3 -m scripts.cutover stage"
        in (Path(__file__).resolve().parents[2] / "scripts/deploy-idle.sh").read_text()
    )


def test_deploy_idle_requires_s3_backup_bucket(monkeypatch):
    monkeypatch.setattr("scripts.cutover.aws.boto3.Session", Mock())
    monkeypatch.setenv("MIMIR_MAINTENANCE_KVS_ARN", "test-store")
    monkeypatch.delenv("S3_BACKUP_BUCKET", raising=False)
    with pytest.raises(KeyError, match="S3_BACKUP_BUCKET"):
        Hosting()


def test_deploy_idle_sets_live_galdr_model_on_update():
    binding = Hosting._runtime_settings(
        {"EnvironmentName": "mimir-idle"},
        "r1",
        "postgresql://stage@localhost/fixture",
        "staging",
        "key",
        {},
    )
    assert binding["GALDR_MODEL"] == "claude-sonnet-5-5"
