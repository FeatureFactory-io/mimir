"""Exercise the cloud ledger's non-destructive laptop migration contract."""
from decimal import Decimal
from unittest.mock import Mock

from botocore.exceptions import ClientError
import pytest

from scripts.operations.cloud_event_custody import checkpoint


def legacy(**changes):
    values = dict(id="issue:7:19",kind="issue",subject="7",received=12.5,due=14.25,
                  attempts=2,completed=None,report=None,notified=None)
    return values | changes


def test_checkpoint_with_waiting_issue_preserves_original_due_and_attempts():
    table = Mock()
    assert checkpoint(table, legacy())
    item = table.put_item.call_args.kwargs["Item"]
    assert item["due"] == Decimal("14.25") and item["attempts"] == 2 and item["lane"] == "ordinary"
    assert table.put_item.call_args.kwargs["ConditionExpression"] == "attribute_not_exists(id)"


def test_checkpoint_with_completed_investigation_preserves_report_for_notification():
    table = Mock()
    assert checkpoint(table, legacy(kind="production",completed=13.2,report='{"owner_update":"delivery pending"}'))
    item = table.put_item.call_args.kwargs["Item"]
    assert item["completed"] == Decimal("13.2") and item["lane"] == "urgent" and item["report"]


def test_checkpoint_with_existing_event_keeps_cloud_progress():
    table = Mock()
    table.put_item.side_effect = ClientError({"Error":{"Code":"ConditionalCheckFailedException"}},"PutItem")
    table.get_item.return_value = {"Item":{"kind":"issue","subject":"7","completed":14}}
    assert not checkpoint(table,legacy())
    table.update_item.assert_not_called()


def test_checkpoint_with_colliding_subject_fails_closed():
    table = Mock()
    table.put_item.side_effect = ClientError({"Error":{"Code":"ConditionalCheckFailedException"}},"PutItem")
    table.get_item.return_value = {"Item":{"kind":"issue","subject":"8"}}
    with pytest.raises(ValueError,match="different"):
        checkpoint(table,legacy())


@pytest.mark.parametrize("change",[{"attempts":True},{"id":""},{"due":-1},{"kind":"typo"}])
def test_checkpoint_with_invalid_record_rejects_before_write(change):
    table = Mock()
    with pytest.raises(ValueError):
        checkpoint(table,legacy(**change))
    table.put_item.assert_not_called()
