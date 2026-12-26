"""Dispatch the fixed private-listener automation for an independently identified queued job."""
import json
from datetime import UTC, datetime, timedelta
from typing import Any, Callable
from urllib.request import HTTPRedirectHandler, Request, build_opener

import boto3
from botocore.exceptions import ClientError

from .cloud_runner_recovery import MAX_INVENTORY_AGE, QUAL_REVISION, admit_idle_listener, admit_job, original_ticket
from .private_pool import BUCKET, KEY

REPO = "https://api.github.com/repos/FeatureFactory-io/mimir"
AUTOMATION = "MimirRecoverOriginalStagingJob"
RUNBOOK_HASH = "b9df4d3e30f82fe79809374c8d89df84917473220388a25d92e8d3d830b18076"
Record = dict[str, Any]


class FixedOrigin(HTTPRedirectHandler):
    """Refuse redirects while using the repository installation credential."""
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError("Unexpected redirect from the GitHub delivery API")


def _read(path: str, token: str) -> Record:
    request = Request(REPO + path, headers={"Authorization": "Bearer " + token,
                                            "Accept": "application/vnd.github+json"})
    with build_opener(FixedOrigin).open(request, timeout=10) as response:
        return json.load(response)


def _grant(session: boto3.Session, now: datetime) -> str:
    raw = session.client("secretsmanager").get_secret_value(SecretId="/mimir/heimdall/github-installation")
    grant = json.loads(raw["SecretString"])
    if (grant.get("installation_id") != "194942136" or grant.get("repository") != "FeatureFactory-io/mimir"
            or datetime.fromisoformat(grant["expires_at"]) < now + timedelta(seconds=60)):
        raise ValueError("Repository installation grant expired or belongs to a different project")
    return grant["token"]


def _queued(token: str) -> tuple[Record, list[Record]] | None:
    candidates = {}
    for state in ("queued", "in_progress"):
        reply = _read(f"/actions/workflows/qualify-staging.yml/runs?event=workflow_dispatch&status={state}&per_page=100", token)
        if reply["total_count"] > len(reply["workflow_runs"]):
            raise ValueError("Pending protected release list is incomplete")
        for run in reply["workflow_runs"]:
            if run["head_sha"] == QUAL_REVISION and run["head_branch"] == "mimir-cutover-qual-2":
                jobs = _read(f"/actions/runs/{int(run['id'])}/jobs?per_page=100", token)
                if jobs["total_count"] == 1 and len(jobs["jobs"]) == 1 and jobs["jobs"][0]["status"] == "queued":
                    candidates[run["id"]] = run, jobs["jobs"]
    if len(candidates) > 1:
        raise ValueError("Multiple pending deployments require reconciliation")
    return next(iter(candidates.values()), None)


def require_exclusive_delivery(runs: list[Record], original: int) -> None:
    """Prevent listener recovery when another protected delivery is active.

    :param runs: Provider-reported workflow runs.
    :param original: Run that owns this recovery.
    :raises ValueError: When another run can take the same enrolled listener.
    """
    protected = {"mimir-cutover-bcabc9bf", "mimir-cutover-qual-2"}
    if any(run["id"] != original and run["status"] != "completed" and run["head_branch"] in protected for run in runs):
        raise ValueError("Another private delivery is active; keep the listener unchanged")


def complete_state(state: str, ref: str, token: str, read: Callable[[str, str], Record]) -> list[Record]:
    """Read one protected ref and reconcile transient provider count disagreement.

    :param state: Pending GitHub Actions state.
    :param ref: A tag admitted by the private pool's workflow restriction.
    :param token: Current repository installation grant.
    :param read: Authenticated provider read function.
    :return: Complete bounded snapshot of the requested ref and state.
    :raises ValueError: If GitHub cannot confirm complete inventory after a second read.
    """
    path = f"/actions/runs?branch={ref}&status={state}&per_page=100"
    for attempt in range(2):
        result = read(path, token)
        runs = result["workflow_runs"]
        if result["total_count"] == len(runs) and all(r.get("head_branch") == ref for r in runs):
            return runs
        print(json.dumps({"inventory_state":state, "ref":ref, "attempt":attempt+1,
                          "reported":result["total_count"], "returned":len(runs)}), flush=True)
    raise ValueError(f"Incomplete private delivery inventory for {ref} in {state}")


def _exclude_competing_releases(token: str, original: int) -> None:
    for ref in ("mimir-cutover-qual-2", "mimir-cutover-bcabc9bf"):
        for state in ("queued", "in_progress", "waiting", "pending", "requested"):
            require_exclusive_delivery(complete_state(state, ref, token, _read), original)


def refresh_for_job(store: Any, run: int, job: int, now: datetime, dispatch: Callable[[], None]) -> Record:
    """Ask GitHub for current evidence once per pending job per five-minute window.

    :param store: Private versioned operations bucket client.
    :param run: Original validated protected release run.
    :param job: Original queued private job.
    :param now: Cloud time of the evidence request.
    :param dispatch: Fixed GitHub inventory-only request.
    :return: Request or waiting state.
    :raises ClientError: If the durable claim cannot be established.
    """
    window = int(now.timestamp()) // 300
    key = f"provider/runner-groups/3/refresh/{run}/{job}/{window}.json"
    try:
        store.put_object(Bucket=BUCKET, Key=key, IfNoneMatch="*", ContentType="application/json",
                         Body=json.dumps({"run":run,"job":job,"requested":now.isoformat()}).encode())
    except ClientError as exc:
        if exc.response["Error"]["Code"] != "PreconditionFailed":
            raise
        return {"state":"awaiting-protected-inventory"}
    dispatch()
    print(json.dumps({"inventory_requested":True,"run":run,"job":job}), flush=True)
    return {"state":"requested-protected-inventory"}


def _request_inventory(token: str) -> None:
    request = Request(REPO+"/dispatches", method="POST",
                      data=b'{"event_type":"mimir-refresh-runner-inventory"}',
                      headers={"Authorization":"Bearer "+token,"Content-Type":"application/json",
                               "Accept":"application/vnd.github+json"})
    with build_opener(FixedOrigin).open(request, timeout=10) as response:
        if response.status != 204:
            raise ValueError("GitHub did not acknowledge the protected inventory request")


def _stale_observation(session: boto3.Session, now: datetime) -> Record:
    token = _grant(session, now)
    candidate = _queued(token)
    if candidate is None:
        return {"state":"waiting-for-next-inventory"}
    run, job = admit_job(*candidate)
    return refresh_for_job(session.client("s3"),run,job,now,lambda: _request_inventory(token))


def confirm_runbook(document: Record) -> None:
    """Check the installed runbook content before requesting its exact numeric version.

    :param document: Independent Systems Manager readback of the enrolled automation.
    :raises ValueError: If ownership, content or version differs from the qualified install.
    """
    expected = dict(Name=AUTOMATION, Owner="411113550285", Status="Active",
                    Hash=RUNBOOK_HASH, DocumentVersion="1", DocumentType="Automation")
    if any(document.get(key) != value for key, value in expected.items()):
        raise ValueError("The deployed private recovery runbook changed")


def handler(event: Record, context: object) -> Record:
    """Start one bounded automation after verifying the original job and enrolled host.

    :param event: Cloud scheduler observation tick.
    :param context: Lambda runtime context.
    :return: Observation or the provider's automation receipt.
    :raises ValueError: If the admission evidence or the current binding differs.
    """
    session = boto3.Session(region_name="us-east-1")
    obj = session.client("s3").get_object(Bucket=BUCKET, Key=KEY)
    receipt = json.loads(obj["Body"].read())
    now = datetime.now(UTC)
    age = now - datetime.fromisoformat(receipt["observed"])
    if age < -timedelta(seconds=30):
        raise ValueError("Scheduled private runner inventory is missing or time-skewed")
    if age > MAX_INVENTORY_AGE:
        if event.get("check") == "before-listener-exercise":
            return {"state":"waiting-for-next-inventory"}
        return _stale_observation(session, now)
    if receipt["runner"] is None:
        raise ValueError("Private group has no enrolled worker; enrollment recovery required")
    if event.get("check") == "before-listener-exercise":
        admit_idle_listener(receipt, now)
        _exclude_competing_releases(_grant(session, now), 0)
        admit_idle_listener(receipt, datetime.now(UTC))
        return {"state": "certified-idle", "inventory": obj["VersionId"], "observed": receipt["observed"]}
    if receipt["runner"]["status"] == "online":
        return {"state": "online", "inventory": obj["VersionId"]}
    token = _grant(session, now)
    candidate = _queued(token)
    if candidate is None:
        return {"state": "offline-without-queued-stage-job"}
    run, jobs = candidate
    _exclude_competing_releases(token, run["id"])
    latest = _queued(token)
    if latest is None or latest[0]["id"] != run["id"] or latest[1][0]["id"] != jobs[0]["id"]:
        raise ValueError("Original queued job changed during admission")
    run, jobs = latest
    ticket = original_ticket(receipt, run, jobs, datetime.now(UTC))
    ssm = session.client("ssm")
    confirm_runbook(ssm.describe_document(Name=AUTOMATION, DocumentVersion="1")["Document"])
    result = ssm.start_automation_execution(DocumentName=AUTOMATION, DocumentVersion="1",
        Parameters={"Run": [str(run["id"])], "Job": [str(jobs[0]["id"])]}, ClientToken=ticket)
    response = {"automation": result["AutomationExecutionId"], "run": run["id"], "job": jobs[0]["id"], "inventory": obj["VersionId"]}
    print(json.dumps(response), flush=True)
    return response
