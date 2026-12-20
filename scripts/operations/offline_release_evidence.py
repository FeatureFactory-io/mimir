"""Certify the original provider run and native listener recovery before the web phase."""
from datetime import datetime, timedelta
from typing import Any, Mapping, Sequence

from .cloud_runner_recovery import QUAL_REVISION, RUNNER_ID

LISTENER = "i-0e7f4671fcff0dffa"
FALLBACK = timedelta(minutes=20)
Record = Mapping[str, Any]


def original_delivery(original: int, run: Record, jobs: Sequence[Record]) -> int:
    """Identify the exact completed deployment on the enrolled private worker.

    :param original: Provider-issued ID recorded by the hosted driver.
    :param run: Current GitHub workflow run.
    :param jobs: Complete provider job list for this attempt.
    :return: Successful original private job ID.
    :raises ValueError: If the workflow, release, attempt, job or worker differs.
    """
    expected = dict(id=original, head_sha=QUAL_REVISION, head_branch="mimir-cutover-qual-2",
                    path=".github/workflows/qualify-staging.yml", event="workflow_dispatch",
                    run_attempt=1, status="completed", conclusion="success")
    if type(original) is not int or original <= 0 or run.get("repository", {}).get("id") != 1067951860:
        raise ValueError("Unexpected original run identity")
    if any(run.get(k) != v for k,v in expected.items()) or len(jobs) != 1:
        raise ValueError("The original protected deployment did not complete successfully")
    job, = jobs
    expected_job = dict(run_id=original, run_attempt=1, name="deploy", runner_group_id=3,
                        runner_id=RUNNER_ID, status="completed", conclusion="success")
    if any(job.get(k) != v for k,v in expected_job.items()) or type(job.get("id")) is not int or job["id"] <= 0:
        raise ValueError("The original private job did not finish on its enrolled worker")
    return job["id"]


def native_start(command: Record, stopped: datetime) -> bool:
    """Verify a native start within the bounded fault interval.

    :param command: AWS SSM command invocation read from the recovery automation.
    :param stopped: Server-observed completion time of the original stop.
    :return: True for confirmed recovery while the fallback was still pending.
    :raises ValueError: If the fallback could have run or the normal action only observed.
    """
    expected = dict(DocumentName="MimirStartEnrolledCutoverListener", Status="Success",InstanceId=LISTENER)
    marker = f"Enrolled listener action=start host={LISTENER} group=3 runner={RUNNER_ID}"
    end = datetime.fromisoformat(command["ExecutionEndDateTime"])
    if not stopped < end < stopped + FALLBACK - timedelta(seconds=30):
        raise ValueError("Native start cannot be separated from the fallback")
    if any(command.get(k) != v for k,v in expected.items()) or marker not in command["StandardOutputContent"].splitlines():
        raise ValueError("SSM has no native listener start receipt")
    return True
