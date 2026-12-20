"""Start a bounded private-staging exercise from the last cloud-witnessed laptop pulse."""

from datetime import datetime, timedelta
import json
import re
from uuid import UUID, uuid5

from .drill_admission import BUCKET
from .offline_drill import MAX_TRIAL, QUIET_PERIOD
from .pos05_bootstrap import FRESHNESS, MIN_RECOVERY_WINDOW
from .read_pos05_baseline import read_baseline


def after_disconnect(
    enrollment: dict, baseline: dict, seen: datetime, version: str, now: datetime
) -> dict:
    """Bind actual workload expirations to one observed disconnection and its recovery window."""
    end = datetime.fromisoformat(baseline["end"])
    if not seen + QUIET_PERIOD <= end <= now <= end + FRESHNESS:
        raise ValueError(
            "Expected a fresh baseline collected after workstation silence"
        )
    if not re.fullmatch(r"qual-ci-[0-9]+", baseline.get("version", "")):
        raise ValueError("Expected a certified private staging release")
    deadline = seen + MAX_TRIAL
    expires = [
        datetime.fromisoformat(baseline[k]) for k in ("aws_expires", "github_expires")
    ]
    if (
        not version
        or min(expires) <= now
        or max(expires) + MIN_RECOVERY_WINDOW > deadline
    ):
        raise ValueError("Workload grants do not fit the witnessed recovery interval")
    return dict(
        active=True,
        mode="laptop-offline",
        trial=enrollment["trial"],
        armed=seen.isoformat(),
        deadline=deadline.isoformat(),
        baseline=baseline,
        pulse_sha256=enrollment["pulse_sha256"],
        **({"bug_report_digest":enrollment["bug_report_digest"]} if "bug_report_digest" in enrollment else {}),
        disconnect_pulse_version=version,
        aws_expires=baseline["aws_expires"],
        github_expires=baseline["github_expires"],
    )


def _silent(store, trial: str, now: datetime) -> tuple[str, datetime] | None:
    key = f"drills/{trial}/laptop-pulse.json"
    versions = store.list_object_versions(Bucket=BUCKET, Prefix=key, MaxKeys=2).get(
        "Versions", []
    )
    if (
        len(versions) != 2
        or not versions[0]["IsLatest"]
        or any(v["Key"] != key for v in versions)
    ):
        return None
    latest, previous = versions
    seen = latest["LastModified"]
    if (
        seen - previous["LastModified"] < timedelta(seconds=10)
        or now - seen < QUIET_PERIOD
    ):
        return None
    rows = [
        json.load(
            store.get_object(Bucket=BUCKET, Key=key, VersionId=v["VersionId"])["Body"]
        )
        for v in versions
    ]
    if (
        any(r["trial"] != trial or type(r["sequence"]) is not int for r in rows)
        or rows[0]["sequence"] != rows[1]["sequence"] + 1
    ):
        raise ValueError("Expected consecutive laptop pulses for the enrolled trial")
    return latest["VersionId"], seen


def _replace(store, etag: str, value: dict) -> None:
    store.put_object(
        Bucket=BUCKET,
        Key="drills/active.json",
        IfMatch=etag,
        Body=json.dumps(value).encode(),
        ContentType="application/json",
    )


def advance(aws, enrollment: dict, etag: str, now: datetime) -> dict:
    """Advance the enrolled trial once, preserving the original machine preflight across ticks."""
    store = aws.client("s3")
    trial = str(UUID(enrollment["trial"]))
    pulse = _silent(store, trial, now)
    if pulse is None:
        return {"state": "waiting-for-disconnect"}
    version, seen = pulse
    event = str(uuid5(UUID(trial), version))
    cb = aws.client("codebuild")
    if enrollment.get("event") != event:
        build = cb.start_build(
            projectName="mimir-heimdall-worker",
            idempotencyToken=event,
            environmentVariablesOverride=[
                dict(name="HEIMDALL_TASK", value="staging-preflight", type="PLAINTEXT"),
                dict(name="HEIMDALL_EVENT_ID", value=event, type="PLAINTEXT"),
            ],
        )["build"]
        _replace(store, etag, enrollment | dict(event=event, preflight=build["id"]))
        return {"state": "collecting-disconnected-baseline"}
    (build,) = cb.batch_get_builds(ids=[enrollment["preflight"]])["builds"]
    if build["buildStatus"] == "IN_PROGRESS":
        return {"state": "collecting-disconnected-baseline"}
    if build["buildStatus"] != "SUCCEEDED":
        _replace(
            store,
            etag,
            dict(
                active=False,
                trial=trial,
                cloud_status="preflight-failed",
                preflight=build["id"],
            ),
        )
        return {"state": "preflight-failed"}
    baseline = read_baseline(aws, build["id"].split(":")[-1])
    if baseline["event"] != event or _silent(store, trial, now) != pulse:
        return {"state": "witness-changed"}
    try:
        armed = after_disconnect(enrollment, baseline, seen, version, now)
    except ValueError:
        _replace(
            store,
            etag,
            dict(
                active=False,
                trial=trial,
                cloud_status="unqualified-baseline",
                preflight=build["id"],
                checked=now.isoformat(),
            ),
        )
        return {"state": "unqualified-baseline"}
    _replace(store, etag, armed)
    return {"state": "waiting-for-original-grant-expiry"}
