from uuid import uuid4
import pytest
from scripts.operations.stage_owner_receipts import provider_receipt

EVENT = str(uuid4())


def record():
    return {"eventType":"Delivery","mail":{"messageId":"provider-1","destination":["denis@nyu.edu"],
        "tags":{"ses:configuration-set":["mimir-staging-owner"],"incident":[EVENT],"phase":["escalated"]}},
        "delivery":{"recipients":["denis@nyu.edu"],"timestamp":"2026-12-20T00:00:02Z"}}


def test_provider_receipt_with_confirmed_delivery_binds_incident_and_original_message():
    r=provider_receipt(record())
    assert (r["event"],r["message_id"],r["kind"])==(EVENT,"provider-1","Delivery")


def test_provider_receipt_with_acceptance_preserves_undelivered_state():
    data=record(); data["eventType"]="Send"
    assert provider_receipt(data)["kind"]=="Send"


def test_provider_receipt_with_different_destination_rejects():
    data=record(); data["delivery"]["recipients"]=["unexpected"]
    with pytest.raises(ValueError):
        provider_receipt(data)
