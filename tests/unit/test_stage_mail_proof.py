from uuid import uuid4
import pytest
from scripts.operations.stage_mail_proof import certified_delivery

EVENT=str(uuid4())
ROW={"event":EVENT,"phase":"escalated","message_id":"provider-1","kind":"Send"}


def test_certified_delivery_with_acceptance_only_waits_for_delivery():
    assert not certified_delivery([ROW], EVENT,"escalated","provider-1")


def test_certified_delivery_with_multiple_transports_accepts_same_provider_id():
    assert certified_delivery([ROW,ROW,{**ROW,"kind":"Delivery"}], EVENT,"escalated","provider-1")


@pytest.mark.parametrize("row",[{**ROW,"message_id":"second"},{**ROW,"kind":"Bounce"},{**ROW,"event":str(uuid4())}])
def test_certified_delivery_with_conflicting_owner_result_fails(row):
    with pytest.raises(ValueError):
        certified_delivery([ROW,row], EVENT,"escalated","provider-1")
