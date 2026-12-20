"""Admit the original queued qualification job to the fixed private-listener recovery route."""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from .private_pool import WORKFLOWS

QUAL_REVISION = "e599536c2dfc03b4c3b01fe1b2c39d51fccb821a"
MAX_INVENTORY_AGE = timedelta(seconds=90)
MAX_CLOCK_SKEW = timedelta(seconds=30)
RUNNER_ID = 110
Record = dict[str, Any]


def admit_worker(receipt: Record, now: datetime) -> int:
    """Identify the known offline worker from fresh validated provider data.

    :param receipt: Receipt from the protected pool inventory job.
    :param now: Time of the admission decision, including timezone.
    :return: GitHub runner ID for the bound offline worker.
    :raises ValueError: If inventory, timestamp, group, restrictions or member differ.

    Example: admit_worker(receipt, datetime.now(UTC))
    """
    return _admit_member(receipt, now, "offline")


def admit_idle_listener(receipt: Record, now: datetime) -> int:
    """Verify the enrolled worker is online and idle before an authorized drill."""
    return _admit_member(receipt, now, "online")


def _admit_member(receipt: Record, now: datetime, status: str) -> int:
    age = now - datetime.fromisoformat(receipt["observed"])
    if not -MAX_CLOCK_SKEW <= age <= MAX_INVENTORY_AGE:
        raise ValueError("Private pool inventory is stale or from the future")
    if (receipt.get("group") != 3 or receipt.get("repository") != 1067951860
            or set(receipt.get("workflows", [])) != WORKFLOWS):
        raise ValueError("The approved delivery pool access has changed")
    if receipt.get("runner") != {"id": RUNNER_ID, "status": status, "busy": False}:
        raise ValueError("The private runner has a different identity, status or active job")
    return RUNNER_ID


def admit_job(run: Record, jobs: list[Record]) -> tuple[int, int]:
    """Validate the original, unassigned staging job before dispatch.

    :param run: GitHub workflow run from the expected repository.
    :param jobs: Complete job list for this run.
    :return: Original run and job identifiers.
    :raises ValueError: If the release, attempt, target or queue assignment differs.

    Example: admit_job(run, jobs)
    """
    expected = {"event": "workflow_dispatch", "head_sha": QUAL_REVISION, "head_branch": "mimir-cutover-qual-2",
                "path": ".github/workflows/qualify-staging.yml", "run_attempt": 1}
    if run.get("repository", {}).get("id") != 1067951860 or any(run.get(k) != v for k,v in expected.items()):
        raise ValueError("The pending job is outside the protected staging release")
    if len(jobs) != 1:
        raise ValueError("Expected exactly one private staging job")
    job, = jobs
    if (job.get("name") != "deploy" or job.get("run_id") != run["id"] or job.get("status") != "queued"
            or job.get("labels") != ["mimir-cutover"] or job.get("runner_id") not in {None, 0}
            or job.get("conclusion") is not None):
        raise ValueError("The original private deployment job is no longer awaiting assignment")
    if any(type(value) is not int or value <= 0 for value in (run["id"], job["id"])):
        raise ValueError("Invalid delivery run or job identifier")
    return run["id"], job["id"]


def original_ticket(receipt: Record, run: Record, jobs: list[Record], now: datetime) -> str:
    """Bind the automation idempotency token to the original delivery job.

    :param receipt: Protected group inventory collected after the job entered the queue.
    :param run: Provider-reported workflow run.
    :param jobs: Jobs returned for that exact run.
    :param now: Current UTC time.
    :return: Stable SSM Automation client token for this enrolled runner and job.
    :raises ValueError: If any authority, timestamp or original job check fails.
    """
    from uuid import NAMESPACE_URL, uuid5

    worker = admit_worker(receipt, now)
    run_id, job_id = admit_job(run, jobs)
    if datetime.fromisoformat(jobs[0]["created_at"]) > datetime.fromisoformat(receipt["observed"]):
        raise ValueError("Private inventory predates the queued job")
    return str(uuid5(NAMESPACE_URL, f"https://github.com/FeatureFactory-io/mimir/actions/runs/{run_id}/job/{job_id}#runner-{worker}"))
