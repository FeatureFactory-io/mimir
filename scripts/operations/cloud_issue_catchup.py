"""Recover original tracker updates missed by native GitHub wake delivery."""
from datetime import datetime,timedelta
from decimal import Decimal
from typing import Any

from botocore.exceptions import ClientError
from .cloud_event_custody import checkpoint

GRACE=timedelta(minutes=2)


def missed_key(issue: dict, covered: float, now: datetime) -> str | None:
    """Use the native issue timestamp for a deterministic catch-up wake.

    :param issue: Provider issue from the full open inventory.
    :param covered: Latest previously covered update or original legacy receipt time.
    :param now: Current AWS clock.
    :return: Existing event-key format when a change remains uncovered after native grace.
    """
    if "pull_request" in issue:
        return None
    if issue["state"] == "closed":
        if not covered or not issue.get("closed_at"):
            return None
        closed = datetime.fromisoformat(issue["closed_at"])
        if now < closed + GRACE:
            return None
        return f"issue:{int(issue['number'])}:catchup:closed:{int(closed.timestamp())}"
    if issue["state"] != "open":
        return None
    at=datetime.fromisoformat(issue["updated_at"])
    if at+GRACE>now or covered>=at.timestamp()-2:
        return None
    return f"issue:{int(issue['number'])}:catchup:{int(at.timestamp())}"


def observed(table: Any, number: int, timestamp: float) -> None:
    """Advance the issue watermark only after independent provider observation or original custody."""
    try:
        table.update_item(Key={"id":f"issue-watch:{number}"},UpdateExpression="SET covered=:t",
            ConditionExpression="attribute_not_exists(covered) OR covered<:t",
            ExpressionAttributeValues={":t":Decimal(str(timestamp))})
    except ClientError as exc:
        if exc.response["Error"]["Code"]!="ConditionalCheckFailedException":
            raise


def recover(table: Any, issues: list[dict], now: datetime) -> int:
    """Persist genuine missing updates on the original lane and retain normal processing ownership."""
    count=0
    for issue in issues:
        if "pull_request" in issue:
            continue
        number=issue["number"]
        mark=table.get_item(Key={"id":f"issue-watch:{number}"},ConsistentRead=True).get("Item",{})
        key=missed_key(issue,float(mark.get("covered",0)),now)
        if key and issue["state"] == "closed":
            if table.get_item(Key={"id": key}, ConsistentRead=True).get("Item"):
                continue
        if key and checkpoint(table,dict(id=key,kind="issue",subject=str(number),received=now.timestamp(),attempts=0,due=0)):
            count+=1
    return count
