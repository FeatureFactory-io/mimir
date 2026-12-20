from datetime import UTC,datetime,timedelta
import hashlib
import pytest
from scripts.operations.laptop_witness import validate_pulse

TRIAL="4c19bb1e-57d2-4dd9-9427-d6b8ca5c0fb2"
NOW=datetime(2026,12,20,tzinfo=UTC)
TOKEN="a"*64
ARM=dict(active=True,mode="laptop-offline",trial=TRIAL,armed=NOW.isoformat(),deadline=(NOW+timedelta(hours=2)).isoformat(),pulse_sha256=hashlib.sha256(TOKEN.encode()).hexdigest())


def test_validate_pulse_with_bound_witness_accepts_successor():
    assert validate_pulse(ARM,TRIAL,TOKEN,2,1,NOW)


@pytest.mark.parametrize("token,seq,last,time", [("b"*64,2,1,NOW),(TOKEN,4,1,NOW),(TOKEN,True,0,NOW),(TOKEN,2,1,NOW+timedelta(hours=3))])
def test_validate_pulse_with_invalid_identity_sequence_or_clock_refuses(token,seq,last,time):
    assert not validate_pulse(ARM,TRIAL,token,seq,last,time)


def test_validate_pulse_with_unarmed_trial_rejects_even_valid_witness():
    assert not validate_pulse(ARM|{"active":False},TRIAL,TOKEN,2,1,NOW)
