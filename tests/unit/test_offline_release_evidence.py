from datetime import UTC, datetime
import pytest

from scripts.operations.offline_release_evidence import original_delivery, native_start
from scripts.operations.cloud_runner_recovery import QUAL_REVISION

def run():
    return dict(id=77,repository={"id":1067951860},head_sha=QUAL_REVISION,head_branch="mimir-cutover-qual-2",
                path=".github/workflows/qualify-staging.yml",event="workflow_dispatch",run_attempt=1,status="completed",conclusion="success")

def job():
    return dict(id=88,run_id=77,run_attempt=1,name="deploy",runner_id=110,runner_group_id=3,status="completed",conclusion="success")


def test_original_delivery_with_qualified_run_returns_original_job():
    assert original_delivery(77,run(),[job()])==88


@pytest.mark.parametrize("changed",[{"runner_id":111},{"runner_group_id":4},{"run_attempt":2},{"conclusion":"failure"},{"run_id":78}])
def test_original_delivery_with_other_worker_or_outcome_rejects(changed):
    with pytest.raises(ValueError):
        original_delivery(77,run(),[job()|changed])


def test_original_delivery_with_different_protected_revision_rejects():
    with pytest.raises(ValueError):
        original_delivery(77,run()|{"head_sha":"other"},[job()])


def confirmation(action,minutes):
    return dict(DocumentName="MimirStartEnrolledCutoverListener",Status="Success",InstanceId="i-0e7f4671fcff0dffa",
                ExecutionEndDateTime=f"2026-12-20T00:{minutes:02d}:00Z",StandardOutputContent=f"Enrolled listener action={action} host=i-0e7f4671fcff0dffa group=3 runner=110\n")


def test_native_start_with_original_recovery_before_fallback_passes():
    assert native_start(confirmation("start",5),datetime(2026,12,20,tzinfo=UTC))


@pytest.mark.parametrize("action,minute",[("observe",5),("start",20),("start",0)])
def test_native_start_with_fallback_or_observation_rejects(action,minute):
    with pytest.raises(ValueError):
        native_start(confirmation(action,minute),datetime(2026,12,20,tzinfo=UTC))


def test_handler_with_unarmed_trial_cannot_read_github_or_fault_staging(monkeypatch):
    from unittest.mock import Mock
    from scripts.operations import offline_web_phase as web
    aws=Mock()
    monkeypatch.setattr(web.boto3,"Session",lambda **kwargs:aws)
    monkeypatch.setattr(web,"active_trial",lambda store,now:None)
    assert web.handler({},None)=={"state":"inactive"}
    aws.client.assert_called_once_with("s3")


def test_exercise_with_laptop_returning_refuses_web_fault(monkeypatch):
    from datetime import timedelta
    from unittest.mock import Mock
    from scripts.operations import offline_web_phase as web
    aws=Mock()
    arm={"deadline":(datetime.now(UTC)+timedelta(hours=1)).isoformat()}
    monkeypatch.setattr(web,"_healthy",lambda *args:None)
    monkeypatch.setattr(web,"active_trial",lambda *args:(arm,"new-pulse"))
    with pytest.raises(ValueError):
        web._exercise(aws,"trial","old-pulse",arm,{})
    aws.client.assert_called_once_with("s3")
