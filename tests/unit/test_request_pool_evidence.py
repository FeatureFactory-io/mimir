from datetime import UTC, datetime
from unittest.mock import Mock
from botocore.exceptions import ClientError
import pytest
from scripts.operations.queued_listener import refresh_for_job


def test_refresh_for_job_with_new_request_dispatches_only_after_durable_claim():
    services=Mock()
    result=refresh_for_job(services.store,77,88,datetime(2026,12,20,tzinfo=UTC),services.dispatch)
    assert result["state"]=="requested-protected-inventory"
    assert [call[0] for call in services.method_calls]==["store.put_object","dispatch"]
    key=services.store.put_object.call_args.kwargs["Key"]
    assert key == f"provider/runner-groups/3/refresh/77/88/{int(datetime(2026,12,20,tzinfo=UTC).timestamp())//300}.json"
    assert services.store.put_object.call_args.kwargs["IfNoneMatch"]=="*"


def test_refresh_for_job_with_existing_window_never_redispatches():
    store=Mock()
    store.put_object.side_effect=ClientError({"Error":{"Code":"PreconditionFailed"}},"PutObject")
    dispatch=Mock()
    assert refresh_for_job(store,77,88,datetime.now(UTC),dispatch)["state"]=="awaiting-protected-inventory"
    dispatch.assert_not_called()


def test_refresh_for_job_with_denied_claim_never_dispatches():
    store=Mock()
    store.put_object.side_effect=ClientError({"Error":{"Code":"AccessDenied"}},"PutObject")
    dispatch=Mock()
    with pytest.raises(ClientError):
        refresh_for_job(store,77,88,datetime.now(UTC),dispatch)
    dispatch.assert_not_called()
