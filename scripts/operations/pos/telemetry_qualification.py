"""Stop and restart a disposable host telemetry collector to qualify missing-data paging."""

import datetime as dt
import json
import math
import time
import uuid
from threading import Event, Thread
from types import TracebackType
from typing import Self

import boto3
from botocore.exceptions import BotoCoreError, ClientError

from ..staging_watch import REGION
from .qualification_common import (
    dimensions_for,
    install_alarm,
    qualification_lock,
    remove_alarm,
    staging_command,
    target_guard,
    wait_state,
)

ALARM = "mimir-staging-pos-qualification-telemetry"
NAMESPACE = "Mimir/POS"
METRIC = "TelemetryHealthy"


def uptime_seconds(output: str) -> float:
    """Require a finite positive Linux uptime before reporting collector health."""
    fields = output.split()
    if len(fields) != 2:
        raise ValueError("Unexpected Linux uptime")
    uptime = float(fields[0])
    if not math.isfinite(uptime) or uptime <= 0:
        raise ValueError("Invalid Linux uptime")
    return uptime


def record(event: str, **details: object) -> None:
    """Write a timestamped lifecycle or source receipt outside CloudWatch."""
    print(
        json.dumps(
            {"time": dt.datetime.now(dt.UTC).isoformat(), "event": event, **details}
        ),
        flush=True,
    )


def heartbeat(session: boto3.Session, dims: list) -> None:
    """Publish a heartbeat only after a real staging SSM kernel read succeeds."""
    result = staging_command(
        session, "cat /proc/uptime", "POS-05 disposable collector source"
    )
    uptime = uptime_seconds(result["StandardOutputContent"])
    stamp = dt.datetime.fromisoformat(result["ExecutionEndDateTime"])
    session.client("cloudwatch").put_metric_data(
        Namespace=NAMESPACE,
        MetricData=[
            {
                "MetricName": METRIC,
                "Value": 1,
                "Unit": "Count",
                "Dimensions": dims,
                "Timestamp": stamp,
            }
        ],
    )
    record(
        "heartbeat", ssm=result["CommandId"], uptime=uptime, sample=stamp.isoformat()
    )


class Source:
    """A disposable collector with joinable stop and bounded lifetime."""

    def __init__(self, dimensions: list) -> None:
        self.dimensions = dimensions
        self.stop_requested = Event()
        self.first_sample = Event()
        self.thread = Thread(target=self.collect, daemon=True)
        self.error = None

    def collect(self) -> None:
        """Observe a real host roughly once per 30 seconds until explicitly stopped."""
        session = boto3.Session(region_name=REGION)
        deadline = time.monotonic() + 900
        try:
            while not self.stop_requested.is_set() and time.monotonic() < deadline:
                heartbeat(session, self.dimensions)
                self.first_sample.set()
                self.stop_requested.wait(30)
        except (BotoCoreError, ClientError, ValueError, RuntimeError, KeyError) as exc:
            self.error = exc
            self.first_sample.set()

    def __enter__(self) -> Self:
        record("starting-collector")
        self.thread.start()
        if not self.first_sample.wait(120) or self.error:
            self.__exit__(None, None, None)
            raise RuntimeError(
                "Disposable collector failed before its first publication"
            ) from self.error
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.stop_requested.set()
        self.thread.join(120)
        if self.thread.is_alive():
            raise TimeoutError("Collector did not stop")
        record("collector-stopped")
        if self.error:
            raise RuntimeError("Disposable collector failed") from self.error


def run() -> None:
    """Watch genuine heartbeat cessation and restoration on an isolated staging series."""
    session = boto3.Session(region_name=REGION)
    revision = target_guard(session)
    cw = session.client("cloudwatch")
    if cw.describe_alarms(AlarmNames=[ALARM])["MetricAlarms"]:
        raise RuntimeError("Qualification telemetry alarm already exists")
    key = uuid.uuid4().hex
    dims = dimensions_for(key)
    record("qualification", key=key, revision=revision)
    try:
        with Source(dims):
            install_alarm(cw, ALARM, dims, METRIC, 1, "Count", "breaching")
            wait_state(cw, "OK", 180, ALARM)
        wait_state(cw, "ALARM", 540, ALARM)
        with Source(dims):
            wait_state(cw, "OK", 180, ALARM)
    finally:
        remove_alarm(cw, ALARM, dims)


if __name__ == "__main__":
    with qualification_lock("telemetry"):
        run()
