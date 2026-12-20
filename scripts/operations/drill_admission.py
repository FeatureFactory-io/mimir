"""Admit a single cloud drill using only the installed workload and staging evidence."""
from datetime import datetime, timedelta
import json

from botocore.exceptions import ClientError

from .offline_drill import admit_offline_interval

BUCKET = "mimir-heimdall-operations-411113550285-us-east-1"


def read_record(s3, key: str) -> tuple[dict, dict]:
    """Read JSON and retain its independent S3 version and timestamp."""
    resource = s3.get_object(Bucket=BUCKET, Key=key)
    return json.loads(resource["Body"].read()), {k: resource[k] for k in ("LastModified", "VersionId")}


def claim(s3, key: str, receipt: dict) -> bool:
    """Record an action claim once. S3 prevents competing owners from acquiring it."""
    try:
        s3.put_object(Bucket=BUCKET, Key=key, Body=json.dumps(receipt,sort_keys=True).encode(),
                      ContentType="application/json", IfNoneMatch="*")
    except ClientError as exc:
        if exc.response["Error"]["Code"] != "PreconditionFailed":
            raise
        return False
    return True


def active_trial(s3, now: datetime) -> tuple[dict, str] | None:
    """Verify the approved operating interval and latest witnessed workstation pulse.

    :param s3: AWS client for the private operations bucket.
    :param now: Current time at the cloud dispatcher.
    :return: Approved trial and versioned pulse receipt, or None while unarmed.
    :raises ValueError: If either credential or isolation requirement is unmet.
    """
    arm, _ = read_record(s3, "drills/active.json")
    if arm.get("active") is not True:
        return None
    from uuid import UUID
    trial = str(UUID(arm["trial"]))
    if arm.get("mode") != "laptop-offline" or not datetime.fromisoformat(arm["armed"]) <= now <= datetime.fromisoformat(arm["deadline"]):
        return None
    key = f"drills/{trial}/laptop-pulse.json"
    actual = s3.list_object_versions(Bucket=BUCKET, Prefix=key, MaxKeys=3)
    versions = [v for v in actual.get("Versions", []) if v["Key"] == key]
    if len(versions) < 2 or not versions[0]["IsLatest"]:
        return None
    pulse, source = read_record(s3, key)
    if arm.get("disconnect_pulse_version", source["VersionId"]) != source["VersionId"]:
        return None
    if versions[0]["VersionId"] != source["VersionId"]:
        return None
    previous = s3.get_object(Bucket=BUCKET, Key=key, VersionId=versions[1]["VersionId"])
    prior = json.loads(previous["Body"].read())
    if (prior.get("trial") != trial or type(prior.get("sequence")) is not int
            or prior["sequence"] + 1 != pulse.get("sequence")
            or source["LastModified"]-previous["LastModified"] < timedelta(seconds=10)):
        raise ValueError("Two consecutive server-witnessed workstation pulses are required")
    if (now <= max(datetime.fromisoformat(arm[field]) for field in ("aws_expires","github_expires"))
            or now-source["LastModified"] < timedelta(minutes=3)):
        return None
    admit_offline_interval(arm, pulse, source["LastModified"], now)
    return arm, source["VersionId"]
