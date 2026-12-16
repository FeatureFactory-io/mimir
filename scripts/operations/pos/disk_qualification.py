"""Run the disposable POS-05 staging disk qualification. Invoke as a Python module."""

import base64
import datetime as dt
import json
import shlex
import time
import uuid
import zlib
from pathlib import Path

import boto3
from botocore.client import BaseClient

from ..staging_watch import REGION
from .disk_source import free_percent
from .qualification_common import (
    dimensions_for,
    install_alarm,
    qualification_lock,
    remove_alarm,
    staging_command,
    target_guard,
    wait_state,
)

ALARM = "mimir-staging-pos-qualification-disk"
DIR = Path(__file__).resolve().parent


def remote(session: boto3.Session, key: str, phase: str) -> dict:
    """Run one bounded SSM sample and wait for clean completion."""
    sources = [(DIR / name).read_text() for name in ("host.py", "disk_source.py")]
    packed = base64.b64encode(zlib.compress(json.dumps(sources).encode())).decode()
    program = (
        "import json,base64,zlib; "
        f"h,s=json.loads(zlib.decompress(base64.b64decode({packed!r}))); "
        "host={'__name__':'sampler'}; exec(h,host); impl={'__name__':'qualifier'}; exec(s,impl); "
        f"print(json.dumps(impl['run_phase']({key!r},{phase!r},host['filesystems'])))"
    )
    cmd = "unshare --mount --propagation private python3 -c " + shlex.quote(program)
    invocation = staging_command(session, cmd, "POS-05 disposable disk " + phase)
    result = json.loads(invocation["StandardOutputContent"].strip())
    print(json.dumps(result), flush=True)
    return result


def publish(cw: BaseClient, dims: list, sample: dict) -> None:
    """Publish only a measured sample, with the time captured on the host."""
    cw.put_metric_data(
        Namespace="Mimir/POS",
        MetricData=[
            {
                "MetricName": "FilesystemFreePct",
                "Dimensions": dims,
                "Value": free_percent(sample),
                "Unit": "Percent",
                "Timestamp": dt.datetime.fromtimestamp(sample["timestamp"], dt.UTC),
            }
        ],
    )


def run() -> None:
    """Verify baseline, pressure, recovery and eventual missing input before teardown."""
    session = boto3.Session(region_name=REGION)
    revision = target_guard(session)
    cw = session.client("cloudwatch")
    if cw.describe_alarms(AlarmNames=[ALARM])["MetricAlarms"]:
        raise RuntimeError("Qualification alarm already exists")
    key = uuid.uuid4().hex
    dims = dimensions_for(key)
    print(json.dumps({"qualification": key, "revision": revision}), flush=True)
    try:
        baseline = remote(session, key, "baseline")
        if baseline["percent"] < 50:
            raise RuntimeError("Disposable source baseline lacks headroom")
        publish(cw, dims, baseline)
        install_alarm(cw, ALARM, dims, "FilesystemFreePct", 8, "Percent", "missing")
        wait_state(cw, "OK", 180, ALARM)
        exercise(session, cw, key, dims, baseline)
    finally:
        try:
            remote(session, key, "cleanup")
        finally:
            remove_alarm(cw, ALARM, dims)


def exercise(
    session: boto3.Session, cw: BaseClient, key: str, dims: list, baseline: dict
) -> None:
    """Verify both physical states and the missing-sample transition."""
    previous_timestamp = baseline["timestamp"]
    for phase, state in (("pressure", "ALARM"), ("recover", "OK")):
        while time.time() // 60 <= previous_timestamp // 60:
            time.sleep(2)
        sample = remote(session, key, phase)
        if sample["uuid"] != baseline["uuid"] or (sample["percent"] < 8) != (
            state == "ALARM"
        ):
            raise ValueError("Measured source failed to change as required")
        if phase == "recover" and sample["free"] < baseline["free"] * 0.99:
            raise ValueError("Capacity did not recover to baseline")
        publish(cw, dims, sample)
        wait_state(cw, state, 180, ALARM)
        previous_timestamp = sample["timestamp"]
    wait_state(cw, "INSUFFICIENT_DATA", 540, ALARM)


if __name__ == "__main__":
    with qualification_lock("disk"):
        run()
