from datetime import UTC,datetime,timedelta
import pytest
from scripts.operations.trial_interruption import interruption_candidate

NOW=datetime(2026,12,20,tzinfo=UTC)
ID="22e60a8f-9362-adfa-2bdb-64eb58faba88"
BUILD="arn:aws:codebuild:us-east-1:411113550285:build/mimir-heimdall-worker:8645a457-be3c-478d-9b65-e004a43e6cf0"
def build():
    variables={"HEIMDALL_TASK":"staging-health","HEIMDALL_EVENT_ID":ID,"HEIMDALL_SIGNAL":"ALARM"}
    return dict(arn=BUILD,projectName="mimir-heimdall-worker",initiator="states/MimirHeimdallStageIncident",buildStatus="IN_PROGRESS",currentPhase="PROVISIONING",startTime=NOW,environment={"environmentVariables":[{"name":k,"value":v} for k,v in variables.items()]})


def test_interruption_candidate_with_original_early_build_returns_event():
    assert interruption_candidate(build(),BUILD,NOW-timedelta(minutes=2))==ID


@pytest.mark.parametrize("changed",[{"currentPhase":"BUILD"},{"buildStatus":"STOPPED"},{"initiator":"operator"},{"arn":"other"},{"projectName":"mimir-reviewed-publisher"},{"startTime":NOW-timedelta(hours=1)}])
def test_interruption_candidate_with_different_origin_or_late_phase_refuses(changed):
    assert interruption_candidate(build()|changed,BUILD,NOW-timedelta(minutes=2)) is None


def test_interruption_worker_with_overlapping_build_events_accepts_burst() -> None:
    from pathlib import Path
    import yaml

    template = Path(__file__).resolve().parents[2] / "infra/operations/pos05-interruption.yaml"
    resources = yaml.load(template.read_text(), Loader=yaml.BaseLoader)["Resources"]
    capacity = int(resources["Driver"]["Properties"]["ReservedConcurrentExecutions"])
    assert capacity >= 4
