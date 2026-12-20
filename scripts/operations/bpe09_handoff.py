"""Keep ordinary tracker defects in OAN custody until the BPE-09 receiver accepts them."""

from datetime import UTC, datetime
import re
from typing import Any

from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

from .cloud_issue_episode import snapshot
from .github_bugs import CLOUD_ACTOR, marker

ACTIVITY_ID = 203
REPOSITORY = "https://github.com/FeatureFactory-io/mimir"
PENDING = "awaiting-receiver"


def request_handoff(table: Any, row: dict) -> bool:
    """Persist one request per live issue episode without overwriting receiver progress.

    :param table: Canonical OAN case table.
    :param row: Strongly consistent issue episode.
    :return: True when this call acquired the handoff.
    """
    number, cycle = row.get("subject", ""), row.get("cycle", "")
    if (
        row.get("kind") != "issue-episode"
        or row.get("disposition") != "investigate"
        or row.get("lane") != "engineering"
        or row.get("bpe09_handoff")
        or not re.fullmatch(r"[1-9][0-9]*", number)
        or not re.fullmatch(r"opened|reopen-[0-9]+", cycle)
        or row["id"] != f"issue-episode:{number}:{cycle}"
    ):
        return False
    request = dict(
        activity_id=ACTIVITY_ID,
        activity="BPE-09",
        owner="Dr. Dobbs v2",
        state=PENDING,
        issue_url=f"{REPOSITORY}/issues/{number}",
        requested_at=datetime.now(UTC).isoformat(),
    )
    try:
        table.update_item(
            Key={"id": row["id"]},
            UpdateExpression="SET bpe09_handoff=:request",
            ConditionExpression="#lane=:lane AND disposition=:open AND tracker_node=:node AND attribute_not_exists(bpe09_handoff)",
            ExpressionAttributeNames={"#lane": "lane"},
            ExpressionAttributeValues={
                ":lane": "engineering",
                ":open": "investigate",
                ":node": row["tracker_node"],
                ":request": request,
            },
        )
    except ClientError as exc:
        if exc.response["Error"]["Code"] != "ConditionalCheckFailedException":
            raise
        return False
    return True


def publish_request(tracker: Any, row: dict) -> int | None:
    """Publish the BPE-09 assignment on the original issue and reconcile duplicate wakes.

    :param tracker: Authenticated Mimir GitHub App client.
    :param row: Canonical case containing the durable request.
    :return: GitHub comment ID, or None for a superseded or emergency case.
    """
    number = int(row["subject"])
    issue, events, comments = tracker.observe(number)
    current = snapshot(number, issue, events, comments, datetime.now(UTC))
    if (
        current["id"] != row["id"]
        or current["disposition"] != "investigate"
        or current["tracker_node"] != row["tracker_node"]
    ):
        return None
    labels = {label["name"].casefold() for label in issue["labels"]}
    if labels.intersection(
        {"sev1", "sev-1", "sev 1", "severity: critical", "severity: sev1"}
    ):
        return None
    signature = marker(issue, row["cycle"], "bpe09-request")
    for comment in comments:
        if comment["user"]["login"] == CLOUD_ACTOR and comment[
            "body"
        ].rstrip().endswith(signature):
            return int(comment["id"])
    body = (
        f"Heimdall has queued episode `{row['id']}` for **Dr. Dobbs v2 — BPE-09 Fix Bug**. "
        "Engineering acceptance is pending. Use the released activity and its rules. Record why the tests missed "
        "the defect, add a failing regression test before implementing the fix, demonstrate green, run the full "
        "regression suite and applicable UI/E2E checks, then record the commit, review/integration authority "
        "and hotfix decision. Return evidence to Heimdall for verification on the affected release. "
        "If a fix is already merged, reconcile its evidence before starting another change.\n\n"
        + signature
    )
    return tracker.comment(number, body)


def route_pending(table: Any, tracker: Any, aws: Any = None) -> int:
    """Reconcile engineering handoffs and expose waiting cases on their original tracker threads."""
    count = 0
    args = dict(
        IndexName="lane-due", KeyConditionExpression=Key("lane").eq("engineering")
    )
    while True:
        page = table.query(**args)
        for item in page["Items"]:
            if not item["id"].startswith("issue-episode:"):
                continue
            row = table.get_item(Key={"id": item["id"]}, ConsistentRead=True).get(
                "Item", {}
            )
            if row.get("disposition") != "investigate":
                continue
            if row.get("bpe09_handoff", {}).get(
                "state", PENDING
            ) == PENDING and not row.get("bpe09_comment"):
                comment = publish_request(tracker, row)
                if comment:
                    count += int(request_handoff(table, row))
                    table.update_item(
                        Key={"id": row["id"]},
                        UpdateExpression="SET bpe09_comment=:c",
                        ConditionExpression="attribute_exists(bpe09_handoff)",
                        ExpressionAttributeValues={":c": comment},
                    )
            if aws is not None and row.get("bpe09_comment"):
                from .bpe09_dispatch import reconcile

                reconcile(aws, table, tracker, row)
        if not page.get("LastEvaluatedKey"):
            return count
        args["ExclusiveStartKey"] = page["LastEvaluatedKey"]
