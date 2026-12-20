"""Verify that a late or retried cloud driver cannot duplicate a protected dispatch."""
import pytest

from scripts.operations.drill_admission import claim
from botocore.exceptions import ClientError


class Store:
    def __init__(self, code: str | None = None):
        self.calls = []
        self.code = code

    def put_object(self, **kwargs):
        self.calls.append(kwargs)
        if self.code:
            raise ClientError({"Error": {"Code": self.code}}, "PutObject")
        return {}


def test_claim_with_first_driver_requires_conditional_create():
    store = Store()
    assert claim(store, "drills/test/dispatch.json", {"run": 22})
    assert store.calls[0]["IfNoneMatch"] == "*"


def test_claim_with_existing_driver_refuses_duplicate_dispatch():
    assert not claim(Store("PreconditionFailed"), "drills/test/dispatch.json", {"run": 22})


def test_claim_with_access_denied_preserves_failure():
    with pytest.raises(ClientError):
        claim(Store("AccessDenied"), "drills/test/dispatch.json", {"run": 22})


@pytest.mark.parametrize(("admission", "expected"), [
    (None, "unarmed-or-outside-window"),
    (({"trial": "approved"}, "pulse-version"), "refresh-inventory"),
])
def test_handler_with_status_only_reads_admission(monkeypatch, admission, expected):
    from unittest.mock import Mock
    from scripts.operations import pos05_driver

    aws = Mock()
    monkeypatch.setattr(pos05_driver.boto3, "Session", lambda **kwargs: aws)
    monkeypatch.setattr(pos05_driver, "active_trial", lambda s3, now: admission)
    assert pos05_driver.handler({"action": "status", "driver": 42}, None) == {"state": expected}
    aws.client.assert_called_once_with("s3")
