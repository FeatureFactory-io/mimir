"""Enroll a laptop for POS-05 or read the trial with its private receipt capability."""

import argparse
from datetime import UTC, datetime, timedelta
import hashlib
import json
import os
from pathlib import Path
import secrets
from urllib.request import Request, build_opener
from uuid import UUID, uuid4

import boto3

from .drill_admission import BUCKET, claim
from .prepare_pos05 import ACTIVE_KEY, WITNESS
from .send_laptop_pulses import FixedDestination


def enroll(path: Path, report_path: Path | None = None) -> str:
    """Persist the private invitation first and compare-and-swap the cloud enrollment."""
    store = boto3.client("s3", region_name="us-east-1")
    obj = store.get_object(Bucket=BUCKET, Key=ACTIVE_KEY)
    previous = json.load(obj["Body"])
    if previous.get("active") is not False:
        raise ValueError("A trial is already enrolled")
    if previous.get("trial") and (
        previous.get("cloud_status") or previous.get("verdict")
    ):
        claim(store, f"drills/{previous['trial']}/outcome.json", previous)
    now = datetime.now(UTC)
    trial, token = str(uuid4()), secrets.token_hex(32)
    deadline = (now + timedelta(days=1)).isoformat()
    invitation = dict(
        endpoint=WITNESS,
        trial=trial,
        token=token,
        deadline=(now + timedelta(days=1, hours=3)).isoformat(),
    )
    with os.fdopen(
        os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w"
    ) as file:
        json.dump(invitation, file)
        file.flush()
        os.fsync(file.fileno())
    arm = dict(
        active=True,
        trial=trial,
        mode="awaiting-disconnect",
        armed=now.isoformat(),
        deadline=deadline,
        pulse_sha256=hashlib.sha256(token.encode()).hexdigest(),
    )
    if report_path is not None:
        report = json.loads(report_path.read_text())
        if set(report) != {"title", "body"} or not all(
            isinstance(v, str) and v.strip() for v in report.values()
        ):
            raise ValueError("Expected an approved bug title and description")
        arm["bug_report_digest"] = hashlib.sha256(
            json.dumps(report, sort_keys=True).encode()
        ).hexdigest()
        if not claim(store, f"drills/{trial}/bug/report.json", report):
            raise ValueError("Duplicate original report")
    if not claim(store, f"drills/{trial}/enrollment.json", arm):
        raise ValueError("Duplicate trial identifier")
    store.put_object(
        Bucket=BUCKET,
        Key=ACTIVE_KEY,
        IfMatch=obj["ETag"],
        Body=json.dumps(arm).encode(),
        ContentType="application/json",
    )
    return trial


def read_receipt(path: Path) -> dict:
    """Read the fixed HTTPS status resource without consulting AWS or GitHub credentials."""
    if path.stat().st_mode & 0o077:
        raise ValueError("Private invitation must be accessible only to its owner")
    invitation = json.loads(path.read_text())
    trial = str(UUID(invitation["trial"]))
    if invitation["endpoint"] != WITNESS:
        raise ValueError("Unexpected witness endpoint")
    req = Request(
        f"{WITNESS}/trials/{trial}/receipt",
        headers={"Authorization": "Bearer " + invitation["token"]},
    )
    with build_opener(FixedDestination).open(req, timeout=15) as response:
        data = json.load(response)
    if data["trial"] != trial:
        raise ValueError("Returned receipt belongs to another trial")
    return data


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("enroll", "receipt"))
    parser.add_argument("invitation", type=Path)
    parser.add_argument("--bug-report", type=Path)
    args = parser.parse_args()
    print(
        json.dumps(
            read_receipt(args.invitation)
            if args.action == "receipt"
            else enroll(args.invitation, args.bug_report)
        )
    )
