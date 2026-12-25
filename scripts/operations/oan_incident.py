"""Track native Mimir alarm episodes through provider and workload verification."""

from datetime import UTC, datetime, timedelta
from hashlib import sha256
import json
import logging
import operator
import os
from typing import Any

import boto3
from botocore.exceptions import ClientError
from boto3.dynamodb.conditions import Key

from .cloud_issue_intake import REPO_URL, TABLE, Tracker
from .github_bugs import CLOUD_ACTOR
from .production_watch import ALARMS
from .cloud_stage_incident import ALARM as STAGE, DOCUMENT, INSTANCE
from .stage_web_recovery import EXPECTED_DATABASE, EXPECTED_REVISION

LOG = logging.getLogger(__name__)
LOG.setLevel(logging.INFO)
HEALTHY = {
    "LessThanThreshold": operator.ge,
    "GreaterThanThreshold": operator.le,
    "GreaterThanOrEqualToThreshold": operator.lt,
    "LessThanOrEqualToThreshold": operator.gt,
}
from .monitoring_group import MEMBERS

TRACKED = (set(ALARMS) - MEMBERS) | {STAGE}
CHECK = timedelta(minutes=5)
STAGING_PREFIX = "mimir-staging-"
INVESTIGATOR = "mimir-heimdall-investigator"


def recovered_windows(
    points: list[dict],
    since: datetime,
    period: int,
    count: int,
    statistic: str,
    limit: float,
    comparison: str,
) -> bool:
    """Require distinct, consecutive, nonbreaching samples after the provider clearance.

    :param points: CloudWatch metric samples in any order.
    :return: Whether the latest complete window proves recovery.
    """
    samples = {p["Timestamp"]: p[statistic] for p in points if p["Timestamp"] >= since}
    times = sorted(samples)[-count:]
    if not times or len(times) != count or comparison not in HEALTHY:
        return False
    return all(HEALTHY[comparison](samples[t], limit) for t in times) and all(
        b - a == timedelta(seconds=period) for a, b in zip(times, times[1:])
    )


def tracked(name: str) -> bool:
    """Decide whether an alarm opens an incident episode.

    :param name: CloudWatch alarm name.
    :return: True for production and staging alarms that are more than warnings.

    Example: tracked("mimir-staging-pos-telemetry") returns True.
    """
    staging = name.startswith(STAGING_PREFIX) and not name.endswith("-warning")
    return name in TRACKED or staging


def request_investigation(builds: Any, table: Any, row: dict, number: int) -> bool:
    """Start the read-only investigator once for an incident episode.

    The private qualification alarm is skipped: its own recovery responder owns it.

    :param builds: CodeBuild client.
    :param table: Event ledger table.
    :param row: Strongly consistent incident episode.
    :param number: Incident issue the report belongs on.
    :return: Whether this call started and recorded a build.
    """
    if row["alarm"] == STAGE or row.get("investigation"):
        return False
    values = {
        "HEIMDALL_CASE": row["id"],
        "HEIMDALL_ALARM": row["alarm"],
        "HEIMDALL_ISSUE": str(number),
        "HEIMDALL_OPENED": row["opening"],
    }
    try:
        build = builds.start_build(
            projectName=INVESTIGATOR,
            idempotencyToken=sha256(row["id"].encode()).hexdigest(),
            environmentVariablesOverride=[
                dict(name=k, value=v, type="PLAINTEXT") for k, v in values.items()
            ],
        )["build"]["id"]
    except ClientError as error:
        # Dispatch must never block recovery verification; the next cycle retries.
        LOG.warning(
            "Investigation not started for %s: %s",
            row["id"],
            error.response["Error"]["Code"],
        )
        return False
    table.update_item(
        Key={"id": row["id"]},
        UpdateExpression="SET investigation=:b",
        ExpressionAttributeValues={":b": build},
    )
    LOG.info("Investigation %s started for %s", build, row["id"])
    return True


def remember(table: Any, name: str, at: datetime, reason: str) -> None:
    """Claim an original transition before publishing to GitHub."""
    stamp = at.astimezone(UTC).isoformat()
    key = "oan-alarm:" + sha256(f"{name}/{stamp}".encode()).hexdigest()
    try:
        table.put_item(
            Item=dict(
                id=key,
                lane="oan-incident",
                due=0,
                alarm=name,
                opening=stamp,
                reason=reason[:1400],
            ),
            ConditionExpression="attribute_not_exists(id)",
        )
    except ClientError as error:
        if error.response["Error"]["Code"] != "ConditionalCheckFailedException":
            raise


def collect(cw: Any, table: Any, now: datetime) -> None:
    """Scan paginated state transitions from a durable watermark, also enrolling current alarms."""
    key = {"id": "oan-alarm:watermark"}
    prior = table.get_item(Key=key, ConsistentRead=True).get("Item", {})
    since = datetime.fromisoformat(
        prior.get("stamp", os.environ["OAN_START"])
    ) - timedelta(minutes=2)
    for page in cw.get_paginator("describe_alarm_history").paginate(
        HistoryItemType="StateUpdate",
        StartDate=since,
        EndDate=now,
        AlarmTypes=["MetricAlarm", "CompositeAlarm"],
    ):
        for row in page["AlarmHistoryItems"]:
            if tracked(row["AlarmName"]):
                state = json.loads(row["HistoryData"])["newState"]
                if state["stateValue"] == "ALARM":
                    remember(
                        table,
                        row["AlarmName"],
                        row["Timestamp"],
                        state.get("stateReason", ""),
                    )
    if not prior:
        for page in cw.get_paginator("describe_alarms").paginate(
            StateValue="ALARM", AlarmTypes=["MetricAlarm", "CompositeAlarm"]
        ):
            for alarm in page["MetricAlarms"] + page["CompositeAlarms"]:
                if tracked(alarm["AlarmName"]):
                    remember(
                        table,
                        alarm["AlarmName"],
                        alarm["StateTransitionedTimestamp"],
                        alarm["StateReason"],
                    )
    table.put_item(Item={**key, "stamp": now.isoformat()})


def opening(row: dict, alarm: dict, now: datetime) -> str:
    """Render a bounded operational notice with impact, criterion and next checks."""
    name = row["alarm"]
    staging = name == STAGE or name.startswith(STAGING_PREFIX)
    role = "isolated staging" if staging else "production"
    if name == STAGE:
        impact = "The private staging web journey may be unavailable. Production is observed separately."
        first = "Check ALB healthy hosts, the bound web container, then authenticated sign-in and dashboard."
    elif any(
        word in name
        for word in (
            "watcher",
            "runner",
            "telemetry",
            "identity",
            "deadletter",
            "monitoring-coverage",
        )
    ):
        impact = "Monitoring or incident delivery coverage is impaired. Customer impact is unconfirmed."
        first = "Inspect the last heartbeat and delivery receipt, then follow the pending job to its destination."
    else:
        impact = "The serving resource or user journey breached its operating criterion. Customer impact awaits verification."
        first = "Resolve the public serving slot, check the named metric and its dependencies, then exercise the affected path."
    criterion = (
        f"{alarm['MetricName']} {alarm['ComparisonOperator']} {alarm['Threshold']} over "
        f"{alarm.get('DatapointsToAlarm',alarm['EvaluationPeriods'])} of {alarm['EvaluationPeriods']} "
        f"{alarm['Period']}-second periods"
        if "MetricName" in alarm
        else "Composite child alarm rule"
    )
    return (
        f"**{role}** · {name}\n\nFirst observed {row['opening']} UTC. {criterion}.\n\n"
        f"{impact}\n\nHeimdall owns investigation. {first} Next check by {(now+CHECK).isoformat()}.\n\n"
        f"[CloudWatch alarm](https://us-east-1.console.aws.amazon.com/cloudwatch/home?region=us-east-1#alarmsV2:alarm/{name})"
    )


def incident_issue(tracker: Tracker, row: dict, alarm: dict, now: datetime) -> dict:
    """Reconcile the unique authenticated issue marker, including ambiguous previous writes."""
    marker = f"<!-- {row['id']} -->"
    if row.get("issue"):
        result = tracker._read(f"{REPO_URL}/issues/{int(row['issue'])}")
        if result["user"]["login"] != CLOUD_ACTOR or marker not in (
            result["body"] or ""
        ):
            raise ValueError("Bound incident thread changed")
        return result
    matches = [
        i
        for i in tracker.pages("issues", state="all", creator=CLOUD_ACTOR)
        if i["user"]["login"] == CLOUD_ACTOR and marker in (i.get("body") or "")
    ]
    if matches:
        (issue,) = matches
        return issue
    data = {
        "title": f"[Operations] {row['alarm']} · {row['opening']}",
        "body": opening(row, alarm, now) + "\n\n" + marker,
    }
    return tracker._read(f"{REPO_URL}/issues", json.dumps(data).encode())


def stage_receipt(ssm: Any, since: datetime, end: datetime) -> str | None:
    """Match a successful fixed web recovery and journey to this incident interval."""
    pages = ssm.get_paginator("list_commands").paginate(
        InstanceId=INSTANCE,
        Filters=[
            {"key": "InvokedAfter", "value": since.isoformat()},
            {"key": "DocumentName", "value": DOCUMENT},
        ],
    )
    for page in pages:
        for c in page["Commands"]:
            if not since <= c["RequestedDateTime"] <= end or c["Status"] != "Success":
                continue
            r = ssm.get_command_invocation(
                CommandId=c["CommandId"], InstanceId=INSTANCE
            )
            lines = r["StandardOutputContent"].splitlines()
            if (
                r["Status"] == "Success"
                and "private staged sign-in and dashboard passed" in lines
                and any(
                    f"revision={EXPECTED_REVISION} database={EXPECTED_DATABASE}" in line
                    for line in lines
                )
            ):
                return c["CommandId"]
    return None


def complete_points(points: list[dict], now: datetime, period: int) -> list[dict]:
    """Exclude partial metric buckets before counting a recovery window."""
    return [
        point
        for point in points
        if point["Timestamp"] + timedelta(seconds=period) <= now
    ]


def production_journey(
    aws: Any, name: str, cleared: datetime, now: datetime
) -> str | None:
    """Accept independent public verification only for the journeys that observer actually exercises."""
    supported = {"mimir-production-service-health", "mimir-production-pos-readiness"}
    if name not in supported:
        return None
    from .urgent_alarm_history import journey

    observation = journey(
        aws.client("logs"), max(cleared, now - timedelta(minutes=7)), now
    )
    if not observation or observation.get("state") != "healthy":
        return None
    proof = observation.get("journey", {})
    if not (
        proof.get("slot") in {"mimir-prod", "mimir-idle"}
        and proof.get("database") == "ok"
        and proof.get("home") == proof.get("login") == 200
        and proof.get("revision")
    ):
        return None
    return (
        f"The independent observer verified the serving route on {proof['slot']}, revision "
        f"{proof['revision']}, database readiness, home and sign-in at {observation['observed']}. "
        f"Provider observation {observation['event']}."
    )


def verified(aws: Any, row: dict, alarm: dict, now: datetime) -> str | None:
    """Corroborate this native transition, recovery window and affected workload before closure."""
    if alarm["StateValue"] != "OK" or "MetricName" not in alarm:
        return None
    start = datetime.fromisoformat(row["opening"])
    cw = aws.client("cloudwatch")
    history = [
        r
        for p in cw.get_paginator("describe_alarm_history").paginate(
            AlarmName=row["alarm"],
            HistoryItemType="StateUpdate",
            StartDate=start,
            EndDate=now,
        )
        for r in p["AlarmHistoryItems"]
    ]
    states = sorted(
        (r["Timestamp"], json.loads(r["HistoryData"])["newState"]["stateValue"])
        for r in history
    )
    if len(states) != 2 or states[0] != (start, "ALARM") or states[1][1] != "OK":
        return None
    cleared = states[1][0]
    stat = alarm["Statistic"]
    points = cw.get_metric_statistics(
        Namespace=alarm["Namespace"],
        MetricName=alarm["MetricName"],
        Dimensions=alarm["Dimensions"],
        StartTime=max(
            cleared,
            now - timedelta(seconds=alarm["Period"] * (alarm["EvaluationPeriods"] + 4)),
        ),
        EndTime=now,
        Period=alarm["Period"],
        Statistics=[stat],
    )["Datapoints"]
    points = complete_points(points, now, alarm["Period"])
    if not recovered_windows(
        points,
        cleared,
        alarm["Period"],
        alarm["EvaluationPeriods"],
        stat,
        alarm["Threshold"],
        alarm["ComparisonOperator"],
    ):
        return None
    if now - max(p["Timestamp"] for p in points) > timedelta(
        seconds=max(240, 3 * alarm["Period"])
    ):
        return None
    if row["alarm"] != STAGE:
        evidence = production_journey(aws, row["alarm"], cleared, now)
        return (
            f"Metric cleared at {cleared.isoformat()} and remained recovered for its configured window. {evidence}"
            if evidence
            else None
        )
    receipt = stage_receipt(aws.client("ssm"), start, cleared)
    if receipt:
        return (
            f"CloudWatch cleared at {cleared.isoformat()}. Two consecutive one-minute healthy-host periods "
            f"verified at {now.isoformat()}. On the bound isolated host, authenticated sign-in and dashboard "
            f"passed on revision {EXPECTED_REVISION[:12]} and the approved staging database. SSM receipt {receipt}."
        )
    return None


def breach_samples(state: dict, unit: str) -> str:
    """Render only provider-observed numeric evidence; keep raw logs out of the issue."""
    data = state.get("stateReasonData", {})
    if isinstance(data, str):
        data = json.loads(data)
    points = []
    for item in data.get("evaluatedDatapoints", [])[:12]:
        at = datetime.fromisoformat(item["timestamp"]).astimezone(UTC).isoformat()
        points.append(
            f"{at}: {float(item['value']):g} {unit} ({float(item['sampleCount']):g} samples)"
        )
    return (
        f"{data.get('statistic','Observed')} by period: " + ", ".join(points)
        if points
        else "Numeric samples unavailable in the native transition."
    )


def publish_observations(
    aws: Any, tracker: Tracker, row: dict, issue: dict, alarm: dict
) -> int:
    """Attach provider observations to the original issue, reconciling replies after retries."""
    marker = f"<!-- {row['id']}:observations -->"
    number = issue["number"]
    comments = tracker.pages(f"issues/{number}/comments")
    existing = [
        c
        for c in comments
        if c["user"]["login"] == CLOUD_ACTOR and c["body"].endswith(marker)
    ]
    if existing:
        (comment,) = existing
        return comment["id"]
    opened = datetime.fromisoformat(row["opening"])
    pages = (
        aws.client("cloudwatch")
        .get_paginator("describe_alarm_history")
        .paginate(
            AlarmName=row["alarm"],
            AlarmTypes=["MetricAlarm", "CompositeAlarm"],
            HistoryItemType="StateUpdate",
            StartDate=opened - timedelta(seconds=1),
            EndDate=opened + timedelta(seconds=1),
        )
    )
    states = [
        json.loads(item["HistoryData"])["newState"]
        for page in pages
        for item in page["AlarmHistoryItems"]
        if item["Timestamp"] == opened
    ]
    if len(states) != 1 or states[0]["stateValue"] != "ALARM":
        return 0
    unit = alarm.get("Unit") or {
        "HealthyHostCount": "Count",
        "CPUUtilization": "Percent",
        "5xxErrorRate": "Percent",
    }.get(alarm.get("MetricName"), "source units")
    body = breach_samples(states[0], unit)
    if "AlarmRule" in alarm:
        body += " Grouped monitoring coverage; inspect the child alarms for the affected capability."
    if alarm.get("MetricName") == "5xxErrorRate":
        body += " Exact failed-request count and affected route require the edge request evidence."
    return tracker.comment(number, body + "\n\n" + marker)


def stage_notice(aws: Any, row: dict, issue: dict, phase: str, body: str) -> str | None:
    """Send a stable, tracker-linked message through the existing fixed-recipient staging route."""
    if row["alarm"] != STAGE:
        return None
    from .stage_owner_dispatch import DELIVERY

    token = row["id"].split(":")[1]
    name = f"oan-{phase}-{token[:56]}"
    payload = json.dumps(
        dict(
            event=token,
            phase=phase,
            subject=f"Mimir isolated staging — {phase}",
            body=body + "\n\n" + issue["html_url"],
        ),
        sort_keys=True,
    )
    states = aws.client("stepfunctions")
    try:
        states.start_execution(stateMachineArn=DELIVERY, name=name, input=payload)
    except states.exceptions.ExecutionAlreadyExists:
        pass
    result = states.describe_execution(
        executionArn=DELIVERY.replace(":stateMachine:", ":execution:") + ":" + name
    )
    if result["input"] != payload or result["status"] not in {"RUNNING", "SUCCEEDED"}:
        raise ValueError("Owner delivery requires reconciliation")
    return (
        json.loads(result["output"])["MessageId"]
        if result["status"] == "SUCCEEDED"
        else None
    )


def reconcile(aws: Any, table: Any, tracker: Tracker, row: dict, now: datetime) -> None:
    """Persist original issue, resolution comment and independently read-back closed state."""
    alarms = aws.client("cloudwatch").describe_alarms(
        AlarmNames=[row["alarm"]], AlarmTypes=["MetricAlarm", "CompositeAlarm"]
    )
    (alarm,) = alarms["MetricAlarms"] + alarms["CompositeAlarms"]
    issue = incident_issue(tracker, row, alarm, now)
    number = issue["number"]
    table.update_item(
        Key={"id": row["id"]},
        UpdateExpression="SET issue=:i, tracker_node=:n",
        ExpressionAttributeValues={":i": number, ":n": issue["node_id"]},
    )
    observation = row.get("evidence_comment") or publish_observations(
        aws, tracker, row, issue, alarm
    )
    if observation and not row.get("evidence_comment"):
        table.update_item(
            Key={"id": row["id"]},
            UpdateExpression="SET evidence_comment=:c",
            ExpressionAttributeValues={":c": int(observation)},
        )
    if row["alarm"] == STAGE and observation and not row.get("opening_message"):
        evidence = tracker._read(f"{REPO_URL}/issues/comments/{int(observation)}")
        opened = stage_notice(
            aws,
            row,
            issue,
            "opened",
            issue["body"].split("<!--")[0].strip()
            + "\n\n"
            + evidence["body"].split("<!--")[0].strip(),
        )
        if opened:
            table.update_item(
                Key={"id": row["id"]},
                UpdateExpression="SET opening_message=:m",
                ExpressionAttributeValues={":m": opened},
            )
    request_investigation(aws.client("codebuild"), table, row, number)
    report = verified(aws, row, alarm, now)
    if not report:
        return
    marker = f"<!-- {row['id']}:recovery -->"
    comments = tracker.pages(f"issues/{number}/comments")
    receipts = [
        c["id"]
        for c in comments
        if c["user"]["login"] == CLOUD_ACTOR and c["body"].endswith(marker)
    ]
    (receipt,) = receipts or [
        tracker.comment(number, "**Recovery verified**\n\n" + report + "\n\n" + marker)
    ]
    url = f"{REPO_URL}/issues/{number}"
    tracker._read(
        url,
        json.dumps({"state": "closed", "state_reason": "completed"}).encode(),
        method="PATCH",
    )
    comment = tracker._read(f"{REPO_URL}/issues/comments/{receipt}")
    if (
        tracker._read(url)["state"] != "closed"
        or comment["user"]["login"] != CLOUD_ACTOR
        or not comment["body"].endswith(marker)
    ):
        raise ValueError("Closure evidence did not read back")
    if row["alarm"] == STAGE:
        delivered = stage_notice(
            aws, row, issue, "recovered", comment["body"].split("<!--")[0].strip()
        )
        if not delivered:
            return
        table.update_item(
            Key={"id": row["id"]},
            UpdateExpression="SET recovery_message=:m",
            ExpressionAttributeValues={":m": delivered},
        )
    table.update_item(
        Key={"id": row["id"]},
        UpdateExpression="SET recovery_comment=:c, verified_at=:t REMOVE #lane",
        ExpressionAttributeNames={"#lane": "lane"},
        ExpressionAttributeValues={":c": receipt, ":t": now.isoformat()},
    )


def handler(event: dict, context: Any) -> dict:
    """Resume all open episodes independently of the existing paging and recovery paths."""
    aws = boto3.Session(region_name="us-east-1")
    table = aws.resource("dynamodb").Table(TABLE)
    now = datetime.now(UTC)
    collect(aws.client("cloudwatch"), table, now)
    args = dict(
        IndexName="lane-due", KeyConditionExpression=Key("lane").eq("oan-incident")
    )
    tracker = Tracker(aws)
    failures = []
    while True:
        page = table.query(**args)
        for entry in page["Items"]:
            try:
                row = table.get_item(Key={"id": entry["id"]}, ConsistentRead=True)[
                    "Item"
                ]
                if row.get("lane") == "oan-incident":
                    reconcile(aws, table, tracker, row, now)
            except Exception:
                LOG.exception("Episode reconciliation failed for %s", entry["id"])
                failures.append(entry["id"])
        if not page.get("LastEvaluatedKey"):
            break
        args["ExclusiveStartKey"] = page["LastEvaluatedKey"]
    if failures:
        raise RuntimeError(f"Pending incidents requiring retry: {len(failures)}")
    return {"observed": now.isoformat()}
