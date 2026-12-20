from uuid import uuid4
import pytest
from scripts.operations.stage_owner_routing import owner_message

EVENT = str(uuid4())
BUILD = "arn:aws:codebuild:us-east-1:411113550285:build/mimir-heimdall-worker:"+str(uuid4())
MACHINE = "arn:aws:states:us-east-1:411113550285:execution:MimirHeimdallStageIncident:"


def test_owner_message_with_original_escalation_uses_fixed_staging_identity():
    msg = owner_message(EVENT, MACHINE+EVENT, BUILD, "escalated")
    assert msg["name"] == "stage-"+EVENT+"-escalated"
    assert "isolated staging" in msg["subject"]
    assert EVENT in msg["body"] and BUILD in msg["body"]


@pytest.mark.parametrize(("event","execution","build","phase"),[
    (EVENT,MACHINE+str(uuid4()),BUILD,"escalated"),(EVENT,MACHINE+EVENT,BUILD,"unknown"),
    (EVENT,MACHINE+EVENT,"unrelated","recovered"),("bogus",MACHINE+EVENT,BUILD,"escalated")])
def test_owner_message_with_unbound_identifier_refuses_routing(event,execution,build,phase):
    with pytest.raises(ValueError):
        owner_message(event,execution,build,phase)
