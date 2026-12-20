from datetime import UTC, datetime
from uuid import uuid4
import pytest
from scripts.operations.stored_release_proof import original_command
from scripts.operations.stage_release_certificate import BUILD, INSTANCE, STAGE
from scripts.operations.stage_web_recovery import EXPECTED_IMAGE,EXPECTED_DATABASE,EXPECTED_REVISION

COMMAND=str(uuid4()); NOW=datetime.now(UTC).isoformat()
CERT=dict(label="qual-ci-123",run=123,job=321,command=COMMAND,environment=STAGE,instance=INSTANCE,
          image=EXPECTED_IMAGE,source=EXPECTED_REVISION,database=EXPECTED_DATABASE,journeys=2,
          preflight=BUILD+str(uuid4()),worker_revision="f"*40,finished=NOW,recorded=NOW)


def test_original_command_with_immutable_original_returns_only_enrolled_command():
    assert original_command(CERT,"qual-ci-123")==COMMAND


@pytest.mark.parametrize(("field","value"),[("run",456),("instance","i-prod"),("environment","other"),
    ("database","live"),("journeys",1),("preflight","elsewhere"),("source","x"),("job",0),
    ("worker_revision","unknown"),("finished","2040-01-01T00:00:00Z")])
def test_original_command_with_different_provider_binding_refuses(field,value):
    with pytest.raises(ValueError):
        original_command({**CERT,field:value},"qual-ci-123")
