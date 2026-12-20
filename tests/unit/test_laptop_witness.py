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


def test_receipt_with_wrong_token_denies_before_reading_outcome() -> None:
    import io
    import json
    from unittest.mock import Mock
    from scripts.operations.laptop_witness import receipt
    store=Mock()
    store.get_object.return_value={"Body":io.BytesIO(json.dumps({"trial":TRIAL,"pulse_sha256":"0"*64}).encode())}
    assert receipt(store, TRIAL, "f"*64)["statusCode"] == 403
    assert store.get_object.call_count == 1


def test_receipt_with_closed_trial_reads_exact_version() -> None:
    import io
    import json
    from unittest.mock import Mock
    from scripts.operations.laptop_witness import receipt
    store=Mock()
    key=f"drills/{TRIAL}/cloud-verdict.json"
    rows=(ARM,dict(trial=TRIAL,active=False,verdict=key,version="original"),
          dict(trial=TRIAL,cloud_status="verified"))
    store.get_object.side_effect=[dict(Body=io.BytesIO(json.dumps(row).encode()),VersionId="original") for row in rows]
    data=json.loads(receipt(store,TRIAL,TOKEN)["body"])
    assert data["verdict"]["cloud_status"]=="verified"
    assert store.get_object.call_args.kwargs["VersionId"]=="original"
    assert store.get_object.call_args.kwargs["Key"]==key
