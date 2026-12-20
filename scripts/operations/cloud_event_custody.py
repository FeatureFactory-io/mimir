"""Transfer durable event ownership without resetting investigation or delivery progress."""
from decimal import Decimal
import logging
from typing import Any, Mapping

from botocore.exceptions import ClientError

LOG = logging.getLogger(__name__)
URGENT = frozenset({"production", "staging", "failure", "recovery"})
ORDINARY = frozenset({"deployment", "issue", "maintenance", "provider"})


def _clock(value: object) -> Decimal:
    """Convert a nonnegative SQLite timestamp without binary rounding in DynamoDB."""
    if type(value) not in (float, int, Decimal):
        raise ValueError("Expected numeric event time")
    result = Decimal(str(value))
    if not result.is_finite() or result < 0:
        raise ValueError("Invalid event time")
    return result


def _item(row: Mapping[str, Any]) -> dict[str, Any]:
    """Validate event identity and preserve each independently committed outcome."""
    if row.get("kind") not in URGENT | ORDINARY:
        raise ValueError("Unknown event kind")
    if any(not isinstance(row.get(key), str) or not row[key] for key in ("id", "subject")):
        raise ValueError("Missing event identity")
    if type(row.get("attempts")) is not int or row["attempts"] < 0:
        raise ValueError("Invalid attempt count")
    item = {key: row[key] for key in ("id", "kind", "subject", "attempts")}
    if "source" in row:
        item["source"] = row["source"]
    for key in ("received", "due"):
        item[key] = _clock(row[key])
    for key in ("completed", "notified"):
        if row.get(key) is not None:
            item[key] = _clock(row[key])
    if row.get("report") is not None:
        if not isinstance(row["report"], str):
            raise ValueError("Invalid saved investigation report")
        item["report"] = row["report"]
    if "completed" not in item or "notified" not in item:
        item["lane"] = "urgent" if row["kind"] in URGENT else "ordinary"
    return item


def checkpoint(table: Any, row: Mapping[str, Any]) -> bool:
    """Install one original event only when its key is absent.

    :param table: Project-owned DynamoDB ledger with string partition key id.
    :param row: Original durable event, including any saved investigation.
    :return: True when first installed, False for an existing matching identity.
    :raises ValueError: If the event is malformed or its key already identifies another event.
    :raises ClientError: If DynamoDB cannot establish custody.

    Example: checkpoint(table, dict(sqlite_row))
    """
    item = _item(row)
    try:
        table.put_item(Item=item, ConditionExpression="attribute_not_exists(id)")
    except ClientError as exc:
        if exc.response["Error"]["Code"] != "ConditionalCheckFailedException":
            raise
        previous = table.get_item(Key={"id": item["id"]}, ConsistentRead=True).get("Item", {})
        if any(previous.get(key) != item[key] for key in ("kind", "subject")):
            raise ValueError("Cloud key identifies a different event") from exc
        LOG.info("Existing cloud event retained", extra={"kind": item["kind"]})
        return False
    LOG.info("Event checkpointed", extra={"kind": item["kind"]})
    return True
