import json
import pytest
from scripts.operations.replay_evidence import original_attempts

def entry(kind,details):
    key = "stateEnteredEventDetails" if kind == "TaskStateEntered" else kind[0].lower()+kind[1:]+"EventDetails"
    return {"type":kind,key:details}

def submitted(arn):
    return entry("TaskSubmitted",{"output":json.dumps({"Build":{"Arn":arn}})})


def test_original_attempts_with_stopped_original_and_successful_retry_returns_retry():
    history=[submitted("first"),entry("TaskFailed",{}),entry("TaskStateEntered",{"name":"RetainFailure"}),
             entry("TaskStateEntered",{"name":"ResumeDispatch"}),submitted("second"),{"type":"ExecutionSucceeded"}]
    assert original_attempts(history,"first")=="second"


@pytest.mark.parametrize("change",["missing_stop","other_first","third_build","repeated_build"])
def test_original_attempts_with_ambiguous_custody_refuses(change):
    history=[submitted("first"),entry("TaskFailed",{}),entry("TaskStateEntered",{"name":"RetainFailure"}),
             entry("TaskStateEntered",{"name":"ResumeDispatch"}),submitted("second"),{"type":"ExecutionSucceeded"}]
    if change=="missing_stop":history.pop(1)
    if change=="third_build":history.insert(5,submitted("third"))
    if change=="repeated_build":history[4]=submitted("first")
    with pytest.raises(ValueError):
        original_attempts(history,"other" if change=="other_first" else "first")
