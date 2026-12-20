import json
from unittest.mock import Mock

import pytest

from scripts.operations.cloud_event_intake import receive


def message(envelope):
    return {"eventSourceARN":"arn:aws:sqs:us-east-1:411113550285:mimir-heimdall-events",
            "messageId":"abc","attributes":{"SentTimestamp":"100500"},"body":json.dumps(envelope)}


def test_receive_with_github_issue_saves_original_before_custody():
    cloud = Mock()
    receive(message({"repo":1067951860,"kind":"issue","number":22,"delivery":381}),cloud.store,cloud.ledger)
    assert [call[0] for call in cloud.method_calls] == ["store.put_object","ledger.put_item"]
    row = cloud.ledger.put_item.call_args.kwargs["Item"]
    assert row["id"] == "issue:22:381" and row["received"] == 100.5 and row["source"].startswith("intake/envelopes/")


def test_receive_with_wrong_queue_leaves_original_untouched():
    cloud = Mock()
    with pytest.raises(ValueError):
        receive(message({})|{"eventSourceARN":"wrong"},cloud.store,cloud.ledger)
    assert not cloud.method_calls


def test_receive_with_failed_archive_preserves_queue_for_retry():
    cloud = Mock()
    cloud.store.put_object.side_effect = RuntimeError("storage unavailable")
    with pytest.raises(RuntimeError):
        receive(message({"repo":1067951860,"kind":"deployment","number":22,"delivery":381}),cloud.store,cloud.ledger)
    cloud.ledger.put_item.assert_not_called()


def test_receive_with_invalid_project_never_enqueues_work():
    cloud = Mock()
    with pytest.raises(ValueError):
        receive(message({"repo":99,"kind":"issue","number":22,"delivery":381}),cloud.store,cloud.ledger)
    assert not cloud.method_calls
