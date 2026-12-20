"""Maintain independent cloud custody for public provider notices and missed promotion wakes."""

from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from hashlib import sha256
import json
from typing import Any
from urllib.request import urlopen
from xml.etree import ElementTree

from botocore.exceptions import ClientError

from .cloud_event_custody import checkpoint

FEEDS = ("cloudfront", "ec2-us-east-1", "rds-us-east-1")
MAX_FEED_BYTES = 2_000_000
BASELINE = datetime.fromisoformat("2026-12-15T17:47:29Z")
BASELINE_RUN = 49606355594
RUNS = "https://api.github.com/repos/FeatureFactory-io/mimir/actions/workflows/promote.yml/runs"


def original_notice(raw: bytes, now: datetime) -> dict[str, bytes]:
    """Return legacy-compatible identities for provider notices in the 48-hour observation window."""
    root = ElementTree.fromstring(raw)
    if root.tag != "rss" or root.find("channel") is None or len(raw) > MAX_FEED_BYTES:
        raise ValueError("Unexpected provider RSS response")
    keys = {}
    for item in root.findall("channel/item"):
        at = parsedate_to_datetime(item.findtext("pubDate"))
        if at > now + timedelta(minutes=5):
            raise ValueError("Provider notice has a future timestamp")
        if now - timedelta(days=2) <= at:
            data = ElementTree.tostring(item)
            keys["provider:" + sha256(data).hexdigest()[:20]] = data
    return keys


def _retain_notice(
    table: Any, s3: Any, feed: str, key: str, data: bytes, now: datetime
) -> bool:
    """Preserve original advisory bytes and all affected feeds across redelivery."""
    source = "provider/notices/" + sha256(data).hexdigest() + ".xml"
    try:
        s3.put_object(
            Bucket="mimir-heimdall-operations-411113550285-us-east-1",
            Key=source,
            Body=data,
            ContentType="application/xml",
            IfNoneMatch="*",
        )
    except ClientError as error:
        if error.response["Error"]["Code"] != "PreconditionFailed":
            raise
    item = table.get_item(Key={"id": key}, ConsistentRead=True).get("Item", {})
    added = False
    if not item:
        added = checkpoint(
            table,
            dict(
                id=key,
                kind="provider",
                subject=feed,
                received=now.timestamp(),
                due=0,
                attempts=0,
                source=source,
            ),
        )
    table.update_item(
        Key={"id": key},
        UpdateExpression="SET #s=:source ADD provider_feeds :feeds",
        ConditionExpression="#k=:provider AND (attribute_not_exists(#s) OR #s=:source)",
        ExpressionAttributeNames={"#s": "source", "#k": "kind"},
        ExpressionAttributeValues={
            ":source": source,
            ":provider": "provider",
            ":feeds": {feed},
        },
    )
    return added


def provider_handler(event: dict, context: object) -> dict:
    """Retain public AWS notices under the original keys even if another source is unavailable."""
    import boto3

    session = boto3.Session(region_name="us-east-1")
    table = session.resource("dynamodb").Table("mimir-heimdall-event-ledger")
    now = datetime.now(UTC)
    result = {}
    failures = []
    for feed in FEEDS:
        try:
            with urlopen(
                f"https://status.aws.amazon.com/rss/{feed}.rss", timeout=10
            ) as reply:
                keys = original_notice(reply.read(MAX_FEED_BYTES + 1), now)
            added = sum(
                _retain_notice(table, session.client("s3"), feed, key, data, now)
                for key, data in keys.items()
            )
            result[feed] = {"observed": len(keys), "new": added}
        except Exception as error:
            failures.append({"feed": feed, "error": type(error).__name__})
    print(
        json.dumps(
            {"observed": now.isoformat(), "feeds": result, "failures": failures}
        ),
        flush=True,
    )
    if failures:
        raise RuntimeError("AWS public advisory observation incomplete")
    return result


def promotion(run: dict) -> str | None:
    """Identify a completed promotion or retry after the last verified legacy serving receipt."""
    if (
        run["repository"]["id"] != 1067951860
        or run["path"] != ".github/workflows/promote.yml"
    ):
        raise ValueError("Unexpected GitHub promotion source")
    number, attempt = run["id"], run["run_attempt"]
    if type(number) is not int or type(attempt) is not int or min(number, attempt) < 1:
        raise ValueError("Invalid promotion run or attempt")
    if (
        run["status"] != "completed"
        or datetime.fromisoformat(run["updated_at"]) < BASELINE
    ):
        return None
    if number == BASELINE_RUN and attempt == 1:
        return None
    return f"deployment:{number}" + (f":attempt:{attempt}" if attempt > 1 else "")


def historical_promotion(run: dict, jobs: list[dict]) -> dict | None:
    """Read job execution clocks before excluding an old promotion with a later metadata update."""
    if (run["repository"]["id"], run["path"], run["status"], run["conclusion"]) != (
        1067951860,
        ".github/workflows/promote.yml",
        "completed",
        "success",
    ):
        return None
    if not jobs or datetime.fromisoformat(run["run_started_at"]) >= BASELINE:
        return None
    for job in jobs:
        if (job["run_id"], job["run_attempt"], job["head_sha"], job["status"]) != (
            run["id"],
            run["run_attempt"],
            run["head_sha"],
            "completed",
        ):
            return None
        if (
            not job.get("completed_at")
            or datetime.fromisoformat(job["completed_at"]) >= BASELINE
        ):
            return None
    return dict(
        state="superseded",
        run=run["id"],
        attempt=run["run_attempt"],
        revision=run["head_sha"],
        verified_later_run=BASELINE_RUN,
        later_receipt=BASELINE.isoformat(),
        metadata_updated=run["updated_at"],
        jobs=[
            {k: j[k] for k in ("id", "name", "conclusion", "completed_at")}
            for j in jobs
        ],
    )


def historical_evidence(tracker: Any, run: dict) -> dict | None:
    """Obtain all job evidence from the specific original attempt before returning a quiet disposition."""
    if datetime.fromisoformat(run["run_started_at"]) >= BASELINE:
        return None
    path = f"https://api.github.com/repos/FeatureFactory-io/mimir/actions/runs/{run['id']}/attempts/{run['run_attempt']}/jobs?per_page=100"
    page = tracker._read(path)
    if len(page["jobs"]) != page["total_count"]:
        return None
    return historical_promotion(run, page["jobs"])


def recover_promotions(tracker: Any, table: Any, now: datetime) -> dict:
    """Traverse provider pages and individual reruns, coalescing with native production events."""
    page = 1
    added = checked = 0
    while True:
        runs = tracker._read(f"{RUNS}?per_page=100&page={page}")["workflow_runs"]
        for latest in runs:
            if datetime.fromisoformat(latest["updated_at"]) < BASELINE:
                continue
            for attempt in range(1, latest["run_attempt"] + 1):
                run = (
                    latest
                    if attempt == latest["run_attempt"]
                    else tracker._read(
                        f"https://api.github.com/repos/FeatureFactory-io/mimir/actions/runs/{latest['id']}/attempts/{attempt}"
                    )
                )
                key = promotion(run)
                if key and historical_evidence(tracker, run) is None:
                    checked += 1
                    added += checkpoint(
                        table,
                        dict(
                            id=key,
                            kind="deployment",
                            subject=str(run["id"]),
                            received=now.timestamp(),
                            due=0,
                            attempts=0,
                        ),
                    )
        if len(runs) < 100:
            return {"completed_attempts": checked, "new": added}
        page += 1
