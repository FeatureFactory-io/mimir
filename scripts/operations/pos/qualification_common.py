"""Staging role guards, CloudWatch alarms and bounded commands shared by POS exercises."""

import fcntl
import json
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import boto3
from botocore.client import BaseClient

from ..production_watch import DISTRIBUTION, serving_slot
from ..staging_watch import ACCOUNT, TOPIC, staging_target

SLOT = "mimir-prod"
INSTANCE = "i-034f9af945f5a6d7e"


@contextmanager
def qualification_lock(kind: str, directory: Path | None = None) -> Iterator[None]:
    """Serialize runs sharing one fixed CloudWatch alarm on the operator host."""
    if kind not in {"disk", "telemetry"}:
        raise ValueError("Unknown qualification kind")
    if directory is None:
        directory = Path.home() / ".local/state/mimir-heimdall-events"
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (directory / f"qualification-{kind}.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise RuntimeError("Qualification already running") from exc
        yield


def target_guard(session: boto3.Session) -> str:
    """Bind remote commands to the current non-serving, healthy staging host."""
    eb = session.client("elasticbeanstalk")
    distribution = session.client("cloudfront").get_distribution(Id=DISTRIBUTION)[
        "Distribution"
    ]
    config = distribution["DistributionConfig"]
    envs = eb.describe_environments(ApplicationName="mimir")["Environments"]
    stage = staging_target(envs, SLOT)
    public = serving_slot(config, envs)
    origins = {origin["DomainName"] for origin in config["Origins"]["Items"]}
    resources = eb.describe_environment_resources(EnvironmentName=SLOT)[
        "EnvironmentResources"
    ]
    if (
        session.client("sts").get_caller_identity()["Account"] != ACCOUNT
        or distribution["Status"] != "Deployed"
        or origins != {public["CNAME"]}
        or stage["CNAME"] in origins
        or (stage["Status"], stage["Health"]) != ("Ready", "Green")
        or [i["Id"] for i in resources["Instances"]] != [INSTANCE]
    ):
        raise RuntimeError("Staging target guard failed")
    return stage["VersionLabel"]


def dimensions_for(key: str) -> list[dict[str, str]]:
    """Return isolated dimensions for one qualification run."""
    return [
        {"Name": "PhysicalSlot", "Value": SLOT},
        {"Name": "Qualification", "Value": key},
    ]


def remove_alarm(cw: BaseClient, alarm: str, dims: list) -> None:
    """Remove an alarm only when its dimensions still identify this exact exercise."""
    rows = cw.describe_alarms(AlarmNames=[alarm])["MetricAlarms"]
    expected = {d["Name"]: d["Value"] for d in dims}
    if not rows:
        return
    if {d["Name"]: d["Value"] for d in rows[0]["Dimensions"]} != expected:
        raise RuntimeError("Qualification alarm ownership changed")
    cw.delete_alarms(AlarmNames=[alarm])
    print(json.dumps({"deleted": alarm}), flush=True)


def wait_state(cw: BaseClient, expected: str, timeout: int, alarm: str) -> None:
    """Wait a bounded time for CloudWatch to evaluate the measured source."""
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        state = cw.describe_alarms(AlarmNames=[alarm])["MetricAlarms"][0]
        if state["StateValue"] == expected:
            print(
                json.dumps(
                    {
                        "state": expected,
                        "at": str(state["StateUpdatedTimestamp"]),
                        "reason": state["StateReason"],
                    }
                ),
                flush=True,
            )
            return
        time.sleep(8)
    raise TimeoutError(f"CloudWatch did not reach {expected}")


def staging_command(session: boto3.Session, shell: str, description: str) -> dict:
    """Run a bounded SSM command after checking the target still has the staging role."""
    target_guard(session)
    ssm = session.client("ssm")
    command = ssm.send_command(
        InstanceIds=[INSTANCE],
        DocumentName="AWS-RunShellScript",
        Parameters={"commands": [shell], "executionTimeout": ["60"]},
        Comment=description,
    )["Command"]["CommandId"]
    print(json.dumps({"ssm": command, "operation": description}), flush=True)
    ssm.get_waiter("command_executed").wait(
        CommandId=command,
        InstanceId=INSTANCE,
        WaiterConfig={"Delay": 2, "MaxAttempts": 36},
    )
    return ssm.get_command_invocation(CommandId=command, InstanceId=INSTANCE)


def install_alarm(
    cw: BaseClient,
    alarm: str,
    dims: list,
    metric: str,
    threshold: float,
    unit: str,
    missing: str,
) -> None:
    """Attach both staging SNS actions to the isolated one-minute source metric."""
    cw.put_metric_alarm(
        AlarmName=alarm,
        Namespace="Mimir/POS",
        MetricName=metric,
        Dimensions=dims,
        Statistic="Minimum",
        Period=60,
        EvaluationPeriods=1,
        DatapointsToAlarm=1,
        Threshold=threshold,
        ComparisonOperator="LessThanThreshold",
        TreatMissingData=missing,
        Unit=unit,
        AlarmActions=[TOPIC],
        OKActions=[TOPIC],
    )
