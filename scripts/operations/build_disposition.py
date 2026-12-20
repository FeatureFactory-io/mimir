"""Verify a build-only delivery against its original GitHub attempt before quiet closure."""

import json
import re
from datetime import datetime
from decimal import Decimal
from typing import Any

from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

from .cloud_issue_episode import REPO_URL
from .cloud_source_watch import historical_evidence

WORKFLOW = ".github/workflows/build-and-deploy.yml"
WORKFLOW_BLOB = "c2e67f7e9b5596cd7fba64b3c01425cd1b12e57f"
BUILD = {
    "Prepare Docker dependency images",
    "Build and Push Docker Images",
    "Run Tests / reports",
} | {f"Run Tests / Tests (runner {index}/4)" for index in range(1, 5)}
SKIP = {
    "Deploy to Idle EB env (staging smoke)",
    "Read-only staging identity and capacity",
    "Bring existing idle environment online",
    "Owned Cedar companion readiness on existing idle",
}


def build_receipt(
    number: int, attempt: int, run: dict, blob: str, jobs: list[dict]
) -> dict | None:
    """Verify the enrolled workflow's successful build and absence of deployment.

    :param number: Original GitHub run number from the validated wake.
    :param attempt: Exact workflow attempt retained in that wake.
    :param run: Provider response for this attempt.
    :param blob: Git object ID of the workflow at the actual run revision.
    :param jobs: Complete provider job inventory for this attempt.
    :return: Original job evidence, or None when a different investigation is required.
    :raises ValueError: If the provider identities disagree.
    """
    if (run["id"], run["run_attempt"], run["repository"]["id"]) != (
        number,
        attempt,
        1067951860,
    ):
        raise ValueError("Unexpected workflow attempt or repository")
    if (run["path"], run["status"], run["conclusion"], blob) != (
        WORKFLOW,
        "completed",
        "success",
        WORKFLOW_BLOB,
    ):
        return None
    if len(jobs) != len(BUILD | SKIP) or {j["name"] for j in jobs} != BUILD | SKIP:
        return None
    for job in jobs:
        expected = "success" if job["name"] in BUILD else "skipped"
        if (
            job["run_id"],
            job["run_attempt"],
            job["head_sha"],
            job["status"],
            job["conclusion"],
        ) != (number, attempt, run["head_sha"], "completed", expected):
            return None
    return dict(
        state="build-only",
        run=number,
        attempt=attempt,
        revision=run["head_sha"],
        workflow_blob=blob,
        jobs=[{k: j[k] for k in ("id", "name", "conclusion")} for j in jobs],
    )


def investigate(tracker: Any, key: str) -> dict | None:
    """Read a complete attempt, its reviewed workflow and all relevant job metadata."""
    match = re.fullmatch(r"deployment:([1-9][0-9]*)(?::attempt:([1-9][0-9]*))?", key)
    if not match:
        raise ValueError("Invalid deployment wake")
    number, attempt = int(match[1]), int(match[2] or "1")
    path = f"{REPO_URL}/actions/runs/{number}/attempts/{attempt}"
    run = tracker._read(path)
    if (run["id"], run["run_attempt"], run["repository"]["id"]) != (
        number,
        attempt,
        1067951860,
    ):
        raise ValueError("Unexpected original GitHub workflow attempt")
    if run["path"] == ".github/workflows/promote.yml":
        return historical_evidence(tracker, run)
    if run["path"] != WORKFLOW or run["conclusion"] != "success":
        return None
    if not re.fullmatch(r"[a-f0-9]{40}", run["head_sha"]):
        raise ValueError("Invalid provider revision")
    blob = tracker._read(f"{REPO_URL}/contents/{WORKFLOW}?ref={run['head_sha']}")["sha"]
    jobs = tracker._read(path + "/jobs?per_page=100")
    if jobs["total_count"] != len(jobs["jobs"]):
        return None
    return build_receipt(number, attempt, run, blob, jobs["jobs"])


def _finish(table: Any, key: str, receipt: dict, now: datetime) -> bool:
    """Conditionally release only original, untouched ordinary work after its evidence is durable."""
    try:
        table.update_item(
            Key={"id": key},
            UpdateExpression="SET #e=:e, completed=:t, #report=:r REMOVE #l",
            ConditionExpression="#l=:ordinary AND #k=:deployment AND subject=:run AND attribute_not_exists(completed) AND attribute_not_exists(#report) AND attribute_not_exists(notified)",
            ExpressionAttributeNames={
                "#l": "lane",
                "#k": "kind",
                "#report": "report",
                "#e": (
                    "build_evidence"
                    if receipt["state"] == "build-only"
                    else "promotion_evidence"
                ),
            },
            ExpressionAttributeValues={
                ":e": receipt,
                ":t": Decimal(str(now.timestamp())),
                ":r": json.dumps({"state": receipt["state"], "owner_update": ""}),
                ":ordinary": "ordinary",
                ":deployment": "deployment",
                ":run": str(receipt["run"]),
            },
        )
    except ClientError as error:
        if error.response["Error"]["Code"] != "ConditionalCheckFailedException":
            raise
        return False
    return True


def finish_quiet_deployments(table: Any, tracker: Any, now: datetime) -> int:
    """Complete verified build-only or superseded original wakes while leaving release and incident work pending."""
    args = dict(IndexName="lane-due", KeyConditionExpression=Key("lane").eq("ordinary"))
    count = 0
    while True:
        page = table.query(**args)
        for record in page["Items"]:
            key = record["id"]
            if not key.startswith("deployment:"):
                continue
            receipt = investigate(tracker, key)
            if receipt is None:
                continue
            count += int(_finish(table, key, receipt, now))
        if not page.get("LastEvaluatedKey"):
            return count
        args["ExclusiveStartKey"] = page["LastEvaluatedKey"]
