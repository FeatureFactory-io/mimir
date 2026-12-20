import json
from uuid import uuid4
import pytest
from scripts.operations.stage_release_certificate import witnessed_release

EVENT=str(uuid4()); COMMAND=str(uuid4()); REVISION="a"*40
LINES=[f"GitHub actor featurefactory-mimir-heimdall[bot], Mimir revision {REVISION}",
       "Verified original CI journey "+COMMAND,
       json.dumps({"event":EVENT,"version":"qual-ci-123","alarm":"OK","decision":"OBSERVE"})]


def test_witnessed_release_with_original_log_returns_workload_verified_command():
    assert witnessed_release(LINES,EVENT,REVISION)==("qual-ci-123",COMMAND)


@pytest.mark.parametrize("lines",[LINES+LINES,LINES[:-1],LINES[:1]+["Verified original CI journey "+str(uuid4())]+LINES[1:],
                                  [LINES[0],LINES[1],LINES[2].replace("OBSERVE","RECOVER")]])
def test_witnessed_release_with_missing_or_conflicting_authority_fails(lines):
    with pytest.raises(ValueError):
        witnessed_release(lines,EVENT,REVISION)
