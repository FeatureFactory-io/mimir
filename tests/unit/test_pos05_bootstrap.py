from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from scripts.operations.pos05_bootstrap import build_arm

NOW = datetime(2026, 12, 20, tzinfo=UTC)
TRIAL = str(uuid4())
BASE = {"aws_expires": (NOW+timedelta(minutes=12)).isoformat(),
        "github_expires": (NOW+timedelta(minutes=52)).isoformat(),
        "end": (NOW-timedelta(seconds=20)).isoformat(), "event": str(uuid4()),
        "revision": "a"*40, "version": "qual-ci-123", "stream": str(uuid4())}
BASE["build"] = "arn:aws:codebuild:us-east-1:411113550285:build/mimir-heimdall-worker:"+BASE["stream"]


def test_build_arm_with_current_baseline_records_grants_and_only_token_digest():
    arm = build_arm(BASE, TRIAL, "f"*64, NOW)
    assert arm["active"] and arm["trial"] == TRIAL and arm["mode"] == "laptop-offline"
    assert arm["baseline"] == BASE
    assert arm["aws_expires"] == BASE["aws_expires"]
    assert arm["github_expires"] == BASE["github_expires"]
    assert "f"*64 not in repr(arm)
    assert datetime.fromisoformat(arm["deadline"]) == NOW + timedelta(hours=3)


@pytest.mark.parametrize(("field","value"), [
    ("aws_expires", NOW.isoformat()),
    ("github_expires",(NOW+timedelta(hours=3)).isoformat()),
    ("end",(NOW+timedelta(seconds=10)).isoformat()),
    ("end",(NOW-timedelta(minutes=6)).isoformat()),
    ("end",NOW.replace(tzinfo=None).isoformat()),
    ("version","mimir-prod"), ("revision","bad"), ("build","wrong"), ("event","invalid"),
])
def test_build_arm_with_invalid_baseline_refuses_authorization(field,value):
    with pytest.raises(ValueError):
        build_arm({**BASE,field:value},TRIAL,"f"*64,NOW)
