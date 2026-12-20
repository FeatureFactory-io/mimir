"""Dispatch an enrolled GitHub bug from durable case custody to the installed cloud child."""

from datetime import datetime
from hashlib import sha256
import re
from typing import Any

from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

PROJECT = "mimir-heimdall-engineering"
RETRY_SECONDS = 600
MAX_AUTHOR_ATTEMPTS = 3
MAX_VERIFY_ATTEMPTS = 2
ACTIVE = {"IN_PROGRESS", "SUCCEEDED"}


def needs_new_candidate(builds: Any, row: dict, previous: dict) -> bool:
    """Request a fresh investigation after inconclusive authorship or exhausted verification."""
    ref = row.get("cloud_investigation", {})
    if row.get("integration_receipt") or ref.get("build") != previous["build"]:
        return False
    if ref.get("state") == "needs-investigation":
        return True
    verification = row.get("verification_dispatch", {})
    if (
        ref.get("state") != "candidate-awaiting-verification"
        or verification.get("candidate") != ref["version"]
        or int(verification.get("attempt", 0)) < MAX_VERIFY_ATTEMPTS
    ):
        return False
    (job,) = builds.batch_get_builds(ids=[verification["build"]])["builds"]
    return job["buildStatus"] not in ACTIVE


def dispatch_case(table: Any, builds: Any, row: dict, now: datetime) -> bool:
    """Start or reconcile the installed job once per episode attempt.

    :param row: Strongly consistent canonical issue read.
    :param now: Scheduler observation time.
    :return: Whether this invocation recorded a dispatch.
    """
    key = row["id"]
    if not (
        row.get("kind") == "issue-episode"
        and row.get("disposition") == "investigate"
        and row.get("lane") == "engineering"
        and re.fullmatch(r"issue-episode:[1-9][0-9]*:(opened|reopen-[0-9]+)", key)
        and key == f"issue-episode:{row['subject']}:{row['cycle']}"
    ):
        return False
    previous = row.get("engineering_dispatch", {})
    if previous:
        if now.timestamp() < int(previous["at"]) + RETRY_SECONDS:
            return False
        (job,) = builds.batch_get_builds(ids=[previous["build"]])["builds"]
        if (
            int(previous["attempt"]) >= MAX_AUTHOR_ATTEMPTS
            or job["buildStatus"] == "IN_PROGRESS"
        ):
            return False
        if job["buildStatus"] == "SUCCEEDED" and not needs_new_candidate(
            builds, row, previous
        ):
            return False
    attempt = int(previous.get("attempt", 0)) + 1
    token = sha256(f"{key}/{attempt}".encode()).hexdigest()
    job = builds.start_build(
        projectName=PROJECT,
        idempotencyToken=token,
        environmentVariablesOverride=[
            dict(name="HEIMDALL_CASE", value=key, type="PLAINTEXT"),
            dict(name="HEIMDALL_TASK", value="issue-investigation", type="PLAINTEXT"),
        ],
    )["build"]
    receipt = dict(build=job["id"], attempt=attempt, at=int(now.timestamp()))
    condition = (
        "attribute_not_exists(engineering_dispatch)"
        if not previous
        else "engineering_dispatch=:old"
    )
    values = {":new": receipt, ":lane": "engineering", ":open": "investigate"}
    if previous:
        values[":old"] = previous
    try:
        table.update_item(
            Key={"id": key},
            ConditionExpression=f"#l=:lane AND disposition=:open AND {condition}",
            ExpressionAttributeNames={"#l": "lane"},
            UpdateExpression="SET engineering_dispatch=:new",
            ExpressionAttributeValues=values,
        )
    except ClientError as error:
        if error.response["Error"]["Code"] != "ConditionalCheckFailedException":
            raise
        return False
    return True


def dispatch_verification(table: Any, builds: Any, row: dict, now: datetime) -> bool:
    """Bind the independent reviewer to the exact versioned engineering candidate."""
    ref = row.get("cloud_investigation", {})
    if (
        ref.get("state") != "candidate-awaiting-verification"
        or row.get("integration_receipt")
        or row.get("lane") != "engineering"
        or row.get("disposition") != "investigate"
    ):
        return False
    old = row.get("verification_dispatch", {})
    if old and old.get("candidate") == ref["version"]:
        if now.timestamp() < int(old["at"]) + RETRY_SECONDS:
            return False
        (previous,) = builds.batch_get_builds(ids=[old["build"]])["builds"]
        if (
            previous["buildStatus"] in ACTIVE
            or int(old["attempt"]) >= MAX_VERIFY_ATTEMPTS
        ):
            return False
    attempt = int(old["attempt"]) + 1 if old.get("candidate") == ref["version"] else 1
    token = sha256(f"{row['id']}/{ref['version']}/{attempt}".encode()).hexdigest()
    job = builds.start_build(
        projectName="mimir-heimdall-bug-verification",
        idempotencyToken=token,
        environmentVariablesOverride=[
            dict(name="HEIMDALL_CASE", value=row["id"], type="PLAINTEXT")
        ],
    )["build"]
    values = {
        ":ref": ref,
        ":new": dict(
            build=job["id"],
            at=int(now.timestamp()),
            candidate=ref["version"],
            attempt=attempt,
        ),
    }
    condition = "attribute_not_exists(verification_dispatch)"
    if old:
        condition = "verification_dispatch=:old"
        values[":old"] = old
    table.update_item(
        Key={"id": row["id"]},
        ConditionExpression="cloud_investigation=:ref AND " + condition,
        UpdateExpression="SET verification_dispatch=:new",
        ExpressionAttributeValues=values,
    )
    return True


def dispatch_pending(table: Any, builds: Any, now: datetime) -> int:
    """Read pending engineering episodes from the original lane and reconcile each attempt."""
    args = dict(
        IndexName="lane-due", KeyConditionExpression=Key("lane").eq("engineering")
    )
    count = 0
    while True:
        page = table.query(**args)
        for entry in page["Items"]:
            if entry["id"].startswith("issue-episode:"):
                row = table.get_item(Key={"id": entry["id"]}, ConsistentRead=True).get(
                    "Item"
                )
                if row:
                    count += int(dispatch_case(table, builds, row, now))
                    count += int(dispatch_verification(table, builds, row, now))
        if not page.get("LastEvaluatedKey"):
            return count
        args["ExclusiveStartKey"] = page["LastEvaluatedKey"]
