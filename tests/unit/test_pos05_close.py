from datetime import UTC,datetime,timedelta
import pytest
from scripts.operations.pos05_close import continuity, replacement_grants

T=datetime(2026,12,20,tzinfo=UTC)
OBS=lambda t: {"state":"healthy","observed":t.isoformat(),"journey":{"database":"ok","home":200,"login":200},
               "request":t.isoformat()}
ARM={"aws_expires":T.isoformat(),"github_expires":(T+timedelta(minutes=10)).isoformat()}
LINES=["GitHub installation grant expires "+(T+timedelta(hours=1)).isoformat(),
       "AWS recovery actor arn:aws:sts::411113550285:assumed-role/MimirHeimdallQualificationRecovery/heimdall-stage-7 expires "+(T+timedelta(minutes=30)).isoformat()]


def test_continuity_with_healthy_observations_covers_window_and_recovery():
    assert continuity([OBS(T+timedelta(minutes=n)) for n in [1,6,11]],T,T+timedelta(minutes=10),T+timedelta(minutes=12))


def test_continuity_with_missing_observation_rejects_gap():
    assert not continuity([OBS(T),OBS(T+timedelta(minutes=17))],T,T+timedelta(minutes=16),T+timedelta(minutes=18))


def test_replacement_grants_with_new_worker_reads_both_expirations():
    assert replacement_grants(ARM,LINES,7,T+timedelta(minutes=15),T+timedelta(minutes=17))["aws_expires"].startswith("2026-12-20T00:30")


def test_replacement_grants_with_worker_before_original_expiry_refuses():
    with pytest.raises(ValueError):
        replacement_grants(ARM,LINES,7,T+timedelta(minutes=5),T+timedelta(minutes=17))
