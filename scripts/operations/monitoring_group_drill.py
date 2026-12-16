"""Exercise native composite routing with isolated high-resolution staging fixtures."""

import json
import time
from uuid import uuid4

import boto3

from .monitoring_group import DRILL, DRILL_APP, RAW_TOPIC, STAGING_FIXTURES
from .staging_watch import ACCOUNT, REGION, TOPIC

MEMBERS = sorted(STAGING_FIXTURES)
NAMESPACE = "Mimir/Qualification"
LABELS = [*MEMBERS, DRILL_APP]


def publish(cw, run: str, states: list[int]) -> None:
    """Emit only to the uniquely dimensioned disposable series."""
    cw.put_metric_data(
        Namespace=NAMESPACE,
        MetricData=[
            {
                "MetricName": n,
                "Dimensions": [{"Name": "Qualification", "Value": run}],
                "Value": v,
                "StorageResolution": 1,
                "Unit": "Count",
            }
            for n, v in zip(LABELS, states, strict=True)
        ],
    )


def alarm_args(name: str, run: str, enabled: bool) -> dict:
    topic = TOPIC if name == DRILL_APP else RAW_TOPIC
    return {
        "AlarmName": name,
        "AlarmDescription": "Disposable staging routing qualification " + run,
        "Namespace": NAMESPACE,
        "MetricName": name,
        "Dimensions": [{"Name": "Qualification", "Value": run}],
        "Period": 10,
        "EvaluationPeriods": 1,
        "Threshold": 1,
        "ComparisonOperator": "LessThanThreshold",
        "TreatMissingData": "ignore",
        "Statistic": "Minimum",
        "ActionsEnabled": enabled,
        "AlarmActions": [topic],
        "OKActions": [topic],
    }


def composite_args(run: str, enabled: bool) -> dict:
    return {
        "AlarmName": DRILL,
        "AlarmDescription": "Disposable staging routing qualification " + run,
        "AlarmRule": " OR ".join(f'ALARM("{n}")' for n in MEMBERS),
        "ActionsEnabled": enabled,
        "AlarmActions": [TOPIC],
        "OKActions": [TOPIC],
    }


def observe(cw, run: str, states: list[int], grouped: str) -> None:
    """Await genuine metric evaluations while keeping every source present."""
    end = time.monotonic() + 240
    expected = {
        n: ("OK" if v else "ALARM") for n, v in zip(LABELS, states, strict=True)
    }
    expected[DRILL] = grouped
    while time.monotonic() < end:
        publish(cw, run, states)
        result = cw.describe_alarms(
            AlarmNames=[*LABELS, DRILL], AlarmTypes=["MetricAlarm", "CompositeAlarm"]
        )
        observed = {
            a["AlarmName"]: a["StateValue"]
            for a in result["MetricAlarms"] + result["CompositeAlarms"]
        }
        if observed == expected:
            print(json.dumps({"at": time.time(), "states": observed}), flush=True)
            return
        time.sleep(8)
    raise TimeoutError(f"Staging qualification transition overdue: {expected}")


def run() -> None:
    session = boto3.Session(region_name=REGION)
    if session.client("sts").get_caller_identity()["Account"] != ACCOUNT:
        raise RuntimeError("Unexpected account")
    cw = session.client("cloudwatch")
    existing = cw.describe_alarms(
        AlarmNames=[DRILL, *LABELS], AlarmTypes=["MetricAlarm", "CompositeAlarm"]
    )
    if existing["MetricAlarms"] or existing["CompositeAlarms"]:
        raise RuntimeError("Existing qualification fixtures")
    key = uuid4().hex
    print(json.dumps({"qualification": key}), flush=True)
    try:
        publish(cw, key, [1, 1, 1])
        for name in LABELS:
            cw.put_metric_alarm(**alarm_args(name, key, False))
        cw.put_composite_alarm(**composite_args(key, False))
        observe(cw, key, [1, 1, 1], "OK")
        cw.enable_alarm_actions(AlarmNames=[*LABELS, DRILL])
        for values, grouped in [
            ([0, 1, 1], "ALARM"),
            ([0, 0, 0], "ALARM"),
            ([1, 0, 1], "ALARM"),
            ([1, 1, 1], "OK"),
        ]:
            observe(cw, key, values, grouped)
    finally:
        result = cw.describe_alarms(
            AlarmNames=[*LABELS, DRILL], AlarmTypes=["MetricAlarm", "CompositeAlarm"]
        )
        for alarms in (result["CompositeAlarms"], result["MetricAlarms"]):
            owned = [
                a["AlarmName"]
                for a in alarms
                if a.get("AlarmDescription")
                == "Disposable staging routing qualification " + key
            ]
            if owned:
                cw.delete_alarms(AlarmNames=owned)


if __name__ == "__main__":
    run()
