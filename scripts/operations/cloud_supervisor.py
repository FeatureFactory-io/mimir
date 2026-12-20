"""Check actual Mimir cloud event intake, responders, original work and owner relay receipts."""

from datetime import UTC, datetime, timedelta
import json
from typing import Any

import boto3

REGION = "us-east-1"
ACCOUNT = "411113550285"
INBOX = "mimir-heimdall-events"
DEAD = "mimir-heimdall-dead-letters"
URL = f"https://sqs.{REGION}.amazonaws.com/{ACCOUNT}/"
ARN = f"arn:aws:sqs:{REGION}:{ACCOUNT}:"
TABLE = "mimir-heimdall-event-ledger"
RUNNERS = (
    "mimir-heimdall-urgent-alarm-history",
    "mimir-heimdall-issue-custody",
    "mimir-heimdall-provider-advisories",
    "mimir-cloud-production-observer",
)
WORK_LIMIT = 1800
RELAY_LIMIT = 600
METRIC_WINDOW = timedelta(minutes=12)


def queue_health(rows: list[dict], now: float) -> dict:
    """Check original queue age and outstanding delivered-to-owner relay receipts.

    :param rows: Complete consistent inventory, including original transferred wakes.
    :param now: AWS observation time in Unix seconds.
    :return: Original event IDs requiring investigation, grouped by reason.
    """
    sources = {r["id"]: r.get("received") for r in rows}
    overdue, unknown, pending = [], [], []
    for row in rows:
        key = row["id"]
        if row.get("lane") in {"engineering", "urgent", "ordinary"}:
            received = row.get("received", sources.get(row.get("first_wake")))
            if received is None or float(received) > now:
                unknown.append(key)
            elif now - float(received) >= WORK_LIMIT:
                overdue.append(key)
        if row.get("notified") is None or now - float(row["notified"]) < RELAY_LIMIT:
            continue
        receipt = row.get("owner_delivery_receipt", {})
        report = json.loads(row.get("report") or "{}")
        if report.get("owner_update") and not (
            receipt.get("original") == key
            and float(row["notified"]) - 1 <= float(receipt.get("seen", 0)) <= now
        ):
            pending.append(key)
    return dict(
        overdue_work=sorted(overdue),
        unverified_age=sorted(unknown),
        pending_owner_receipt=sorted(pending),
    )


def overall(queue: dict, transport: bool, workers: dict[str, bool]) -> bool:
    """Combine independently observed intake, lane checks and original work outcomes."""
    return (
        transport
        and bool(workers)
        and all(workers.values())
        and not any(queue.values())
    )


def worker_observations(watch: Any, now: datetime) -> dict[str, bool]:
    """Read complete native Lambda invocation, failure and throttle statistics for each enrolled worker."""
    queries = []
    for n, name in enumerate(RUNNERS):
        for m, metric in enumerate(("Invocations", "Errors", "Throttles")):
            queries.append(
                dict(
                    Id=f"w{n}m{m}",
                    MetricStat={
                        "Metric": {
                            "Namespace": "AWS/Lambda",
                            "MetricName": metric,
                            "Dimensions": [{"Name": "FunctionName", "Value": name}],
                        },
                        "Period": 60,
                        "Stat": "Sum",
                    },
                    ReturnData=True,
                )
            )
    pages = watch.get_paginator("get_metric_data").paginate(
        StartTime=now - METRIC_WINDOW, EndTime=now, MetricDataQueries=queries
    )
    values = {q["Id"]: 0.0 for q in queries}
    complete = set()
    for page in pages:
        for row in page["MetricDataResults"]:
            if row["StatusCode"] != "Complete":
                raise ValueError("Incomplete worker telemetry")
            values[row["Id"]] += sum(row["Values"])
            complete.add(row["Id"])
    if complete != set(values):
        raise ValueError("Missing worker telemetry")
    return {
        name: values[f"w{n}m0"] > 0
        and values[f"w{n}m1"] == 0
        and values[f"w{n}m2"] == 0
        for n, name in enumerate(RUNNERS)
    }


def intake_observation(aws: Any, now: datetime) -> dict:
    """Verify the live queue binding, age of pending input and absence of dead letters."""
    mappings = aws.client("lambda").list_event_source_mappings(
        FunctionName="mimir-cloud-event-intake", EventSourceArn=ARN + INBOX
    )["EventSourceMappings"]
    sqs = aws.client("sqs")
    attrs = [
        "ApproximateNumberOfMessages",
        "ApproximateNumberOfMessagesNotVisible",
        "ApproximateNumberOfMessagesDelayed",
    ]

    def depth(name: str) -> int:
        return sum(
            int(v)
            for v in sqs.get_queue_attributes(
                QueueUrl=URL + name, AttributeNames=attrs
            )["Attributes"].values()
        )

    inbox, dead = depth(INBOX), depth(DEAD)
    policy = sqs.get_queue_attributes(
        QueueUrl=URL + INBOX, AttributeNames=["RedrivePolicy"]
    )["Attributes"]
    binding = (
        len(mappings) == 1
        and mappings[0]["State"] == "Enabled"
        and mappings[0].get("FunctionResponseTypes") == ["ReportBatchItemFailures"]
        and json.loads(policy["RedrivePolicy"])["deadLetterTargetArn"] == ARN + DEAD
    )
    samples = aws.client("cloudwatch").get_metric_statistics(
        Namespace="AWS/SQS",
        MetricName="ApproximateAgeOfOldestMessage",
        Dimensions=[dict(Name="QueueName", Value=INBOX)],
        StartTime=now - timedelta(minutes=5),
        EndTime=now,
        Period=60,
        Statistics=["Maximum"],
    )["Datapoints"]
    last = max(samples, key=lambda r: r["Timestamp"])["Maximum"] if samples else None
    return dict(
        healthy=binding
        and not dead
        and (not inbox or (last is not None and last < WORK_LIMIT)),
        binding=binding,
        inbox=inbox,
        dead_letters=dead,
        latest_oldest_seconds=last,
    )


def handler(event: dict, context: object) -> dict:
    """Publish the existing EventRunnerHealthy metric from the cloud and log its underlying evidence."""
    aws = boto3.Session(region_name=REGION)
    now = datetime.now(UTC)
    t = aws.resource("dynamodb").Table(TABLE)
    args = dict(
        ConsistentRead=True,
        ProjectionExpression="id,#l,received,first_wake,notified,#r,owner_delivery_receipt",
        ExpressionAttributeNames={"#l": "lane", "#r": "report"},
    )
    rows = []
    while True:
        page = t.scan(**args)
        rows.extend(page["Items"])
        if not page.get("LastEvaluatedKey"):
            break
        args["ExclusiveStartKey"] = page["LastEvaluatedKey"]
    queue = queue_health(rows, now.timestamp())
    transport = intake_observation(aws, now)
    workers = worker_observations(aws.client("cloudwatch"), now)
    healthy = overall(queue, transport["healthy"], workers)
    result = dict(
        observed=now.isoformat(),
        healthy=healthy,
        transport=transport,
        workers=workers,
        queue=queue,
    )
    print(json.dumps(result), flush=True)
    aws.client("cloudwatch").put_metric_data(
        Namespace="Mimir/Production",
        MetricData=[
            dict(
                MetricName="EventRunnerHealthy",
                Timestamp=now,
                Value=int(healthy),
                Unit="Count",
            )
        ],
    )
    return result
