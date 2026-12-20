"""Prepare a cloud trial or atomically arm it with --arm and a private invitation path."""
import argparse
from datetime import UTC, datetime
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
from uuid import UUID, uuid4

import boto3

from .drill_admission import BUCKET
from .pos05_bootstrap import build_arm

ACTIVE_KEY = "drills/active.json"
WITNESS = "https://rneh6xxgkj.execute-api.us-east-1.amazonaws.com"


def prepare(build_id: UUID, invitation: Path | None) -> str:
    """Read live provider records; activate only after persisting the owner's invitation.

    :param build_id: UUID of the original healthy cloud-worker preflight.
    :param invitation: New private local path for activation, or None for read-only validation.
    :return: Trial identifier.
    :raises ValueError: If active state, provider receipts or witness endpoint differ.
    """
    reader = Path(__file__).with_name("read_pos05_baseline.py")
    baseline = json.loads(subprocess.check_output([sys.executable, str(reader), str(build_id)]))
    session = boto3.Session(region_name="us-east-1")
    store = session.client("s3")
    current = store.get_object(Bucket=BUCKET, Key=ACTIVE_KEY)
    if json.loads(current["Body"].read()).get("active") is not False:
        raise ValueError("Another trial owns the active record")
    stack, = session.client("cloudformation").describe_stacks(StackName="MimirPOS05LaptopWitness")["Stacks"]
    endpoint, = (o["OutputValue"] for o in stack["Outputs"] if o["OutputKey"] == "Endpoint")
    if endpoint != WITNESS:
        raise ValueError("Unexpected laptop witness endpoint")
    trial, token = str(uuid4()), secrets.token_hex(32)
    arm = build_arm(baseline, trial, token, datetime.now(UTC))
    if invitation is not None:
        with os.fdopen(os.open(invitation, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as file:
            json.dump(dict(endpoint=endpoint, trial=trial, token=token, deadline=arm["deadline"]), file)
            file.flush()
            os.fsync(file.fileno())
        store.put_object(Bucket=BUCKET, Key=ACTIVE_KEY, IfMatch=current["ETag"],
                         Body=json.dumps(arm).encode(), ContentType="application/json")
    return trial


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build", type=UUID)
    parser.add_argument("--arm", type=Path, metavar="PRIVATE_INVITATION_PATH")
    args = parser.parse_args()
    trial = prepare(args.build, args.arm)
    print("Activated" if args.arm else "Validated without activation", trial)
