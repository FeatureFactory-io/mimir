"""Stage a qualified immutable candidate only after independent archive verification."""

import inspect
from pathlib import Path

from scripts.cutover.aws import Hosting
from scripts.cutover.controller import Release


def test_deploy_idle_runs_backup_before_update_environment():
    body = inspect.getsource(Release._attach_stage)
    assert (
        body.index("self._archive(")
        < body.index("self.db.staging_clone(")
        < body.index("self.host.bind(")
    )
    assert (
        "python3 -m scripts.cutover stage" in Path("scripts/deploy-idle.sh").read_text()
    )


def test_deploy_idle_requires_s3_backup_bucket():
    assert 'os.environ["S3_BACKUP_BUCKET"]' in inspect.getsource(Hosting.__init__)
    assert "pre-migrate/" in inspect.getsource(Hosting.backup)


def test_deploy_idle_sets_live_galdr_model_on_update():
    assert "claude-sonnet-5-5" in inspect.getsource(Hosting._runtime_settings)
