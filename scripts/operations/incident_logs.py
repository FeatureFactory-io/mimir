"""Aggregate request, proxy, application and deployment evidence around one incident.

The repository and its issues are public, so this module reports counts and fixed
vocabulary only: no client addresses, query strings, request paths or free log text.
"""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta
import json
import logging
import re
from typing import Any

from botocore.exceptions import ClientError

LOG = logging.getLogger(__name__)
ENVIRONMENTS = ("mimir-prod", "mimir-idle")
DISTRIBUTION = "E327XORZJUU2N2"
OBSERVER_GROUP = "/aws/lambda/mimir-cloud-production-observer"
ACCESS_LOG = "nginx/access.log"
PROXY_LOG = "nginx/error.log"
APP_LOG = "eb-docker/containers/eb-current-app/stdouterr.log"
BEFORE = timedelta(minutes=20)
AFTER = timedelta(minutes=10)
MAX_PAGES = 20
TOP = 12
MAX_EVENTS = 40
TEXT_LIMIT = 200
LIFECYCLE = ("Starting gunicorn", "Booting worker", "Worker exiting", "WORKER TIMEOUT",
             "Traceback", "Out of memory")
ACCESS = re.compile(r'^(\S+) .*?\[([^\]]{17})[^\]]*\] "[^"]*" (\d{3}) .*?(?:"([^"]*)")?$')
PROXY = re.compile(r"\[(?:error|crit|alert|emerg)\] \S+ (?:\*\d+ )?(.*?)(?:, client:|$)")
EXCEPTION = re.compile(r"^(?:\[ERROR\] )?([A-Za-z_.]*(?:Error|Exception))\b:?\s*(.*)")
PRIVATE = (
    (re.compile(r"\S+@\S+"), "<address>"),
    (re.compile(r"\bi-[0-9a-f]{8,}\b"), "<instance>"),
    (re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}\b"), "<ip>"),
    (re.compile(r"\b\d{12}\b"), "<account>"),
    (re.compile(r"\?\S+"), "?<query>"),
)


def sanitize(text: str) -> str:
    """Remove identifiers from provider-written text.

    :param text: One provider message.
    :return: Bounded text without addresses, instances, accounts or query strings.

    Example: sanitize("from 10.0.0.1") returns "from <ip>".
    """
    for pattern, replacement in PRIVATE:
        text = pattern.sub(replacement, text)
    return text[:TEXT_LIMIT]


def _top(counter: Counter) -> dict:
    """Keep the most frequent entries."""
    return dict(counter.most_common(TOP))


def summarize_access(lines: list[str]) -> dict:
    """Count proxy responses by status and failing minute.

    :param lines: nginx access log lines.
    :return: Totals, without paths or client identities.
    """
    statuses, minutes, clients = Counter(), Counter(), set()
    for line in lines:
        found = ACCESS.match(line)
        if not found:
            continue
        peer, minute, status, forwarded = found.groups()
        statuses[status] += 1
        if status.startswith("5"):
            minutes[minute] += 1
            clients.add(forwarded if forwarded and forwarded != "-" else peer)
    return {
        "statuses": dict(statuses),
        "server_errors_by_minute": dict(sorted(minutes.items())),
        "distinct_clients_with_server_errors": len(clients),
    }


def summarize_proxy_errors(lines: list[str]) -> dict:
    """Count nginx failure texts, dropping the request and client details.

    :param lines: nginx error log lines.
    :return: Failure text to occurrences.
    """
    found = (PROXY.search(line) for line in lines)
    return _top(Counter(sanitize(m.group(1)) for m in found if m))


def _record(line: str) -> tuple[dict | None, str]:
    """Split a container log line into its JSON record, or its plain text."""
    body = line.split("|", 1)[-1].strip()
    try:
        record = json.loads(body)
    except ValueError:
        return None, body
    return (record, body) if isinstance(record, dict) else (None, body)


def _error_label(record: dict) -> str:
    """Name an error by its logger; application messages can carry user data.

    Django's request logger is the exception: its text before the colon is a fixed phrase.
    """
    name = str(record.get("name"))
    if name != "django.request":
        return sanitize(name)
    return sanitize(f"{name}: {str(record.get('message', '')).split(':')[0]}")


def summarize_application(lines: list[str]) -> dict:
    """Count application failures by route template, logger and process lifecycle.

    :param lines: Container output lines.
    :return: Counts built only from code-owned vocabulary.
    """
    responses, loggers, lifecycle = Counter(), Counter(), Counter()
    for line in lines:
        record, text = _record(line)
        if record is None:
            lifecycle.update(word for word in LIFECYCLE if word in text)
        elif record.get("event") == "http_response" and record.get("status_code", 0) >= 500:
            keys = ("status_code", "route", "exception_type", "error_location")
            responses[" ".join(str(record.get(k, "")) for k in keys).strip()] += 1
        elif record.get("levelname") in ("ERROR", "CRITICAL"):
            loggers[_error_label(record)] += 1
    return {
        "server_errors": _top(responses),
        "errors_by_logger": _top(loggers),
        "lifecycle": dict(lifecycle),
    }


def _receipt(line: str) -> str | None:
    """Reduce one observer line to its probe outcome or exception."""
    record, text = _record(line)
    if record and "state" in record:
        journey = record.get("journey") or {}
        if journey:
            return (f"{record['state']}: slot={journey.get('slot')} "
                    f"label={journey.get('version')} revision={journey.get('revision')}")
        return f"{record['state']}: {record.get('error', '')}"
    found = EXCEPTION.match(text)
    return f"{found.group(1)}: {found.group(2)}" if found else None


def summarize_observer(lines: list[str]) -> dict:
    """Count the production observer's probe outcomes and exceptions.

    :param lines: Observer function log lines.
    :return: Outcome to occurrences.
    """
    found = (_receipt(line) for line in lines)
    return _top(Counter(sanitize(item) for item in found if item))


def _lines(client: Any, group: str, start: datetime, end: datetime) -> list[str]:
    """Read a bounded window of one log group."""
    pages = client.get_paginator("filter_log_events").paginate(
        logGroupName=group,
        startTime=int(start.timestamp() * 1000),
        endTime=int(end.timestamp() * 1000),
        PaginationConfig={"MaxItems": MAX_PAGES * 1000},
    )
    return [line for page in pages for event in page["events"]
            for line in event["message"].splitlines()]


def _summary(client: Any, group: str, window: tuple, summarize: Any) -> dict:
    """Summarize one log group, recording an unreadable source as a gap."""
    try:
        lines = _lines(client, group, *window)
    except ClientError as error:
        LOG.warning("Log source %s unavailable: %s", group, error)
        return {"unavailable": error.response["Error"]["Code"]}
    return {"lines_read": len(lines), **summarize(lines)}


def _environment(client: Any, name: str, window: tuple) -> dict:
    """Summarize the three web-tier logs of one environment."""
    root = f"/aws/elasticbeanstalk/{name}/var/log/"
    sources = (
        ("access", ACCESS_LOG, summarize_access),
        ("proxy_errors", PROXY_LOG, lambda x: {"failures": summarize_proxy_errors(x)}),
        ("application", APP_LOG, summarize_application),
    )
    return {key: _summary(client, root + path, window, fn) for key, path, fn in sources}


def _deployment_events(beanstalk: Any, window: tuple) -> list:
    """Read environment deployments and health changes in the window."""
    found = []
    for name in ENVIRONMENTS:
        events = beanstalk.describe_events(
            EnvironmentName=name, StartTime=window[0] - timedelta(hours=1),
            EndTime=window[1], MaxRecords=MAX_EVENTS,
        )["Events"]
        found += [(str(e["EventDate"]), name, sanitize(e["Message"])) for e in events]
    return sorted(found)


def _edge_requests(cloudwatch: Any, window: tuple) -> list:
    """Read per-minute CloudFront request and error volumes."""
    rows = []
    for metric, statistic in (("Requests", "Sum"), ("5xxErrorRate", "Average")):
        points = cloudwatch.get_metric_statistics(
            Namespace="AWS/CloudFront", MetricName=metric,
            Dimensions=[{"Name": "DistributionId", "Value": DISTRIBUTION},
                        {"Name": "Region", "Value": "Global"}],
            StartTime=window[0], EndTime=window[1], Period=60, Statistics=[statistic],
        )["Datapoints"]
        rows += [(str(p["Timestamp"]), metric, round(p[statistic], 2)) for p in points]
    return sorted(rows)


def collect_logs(aws: Any, environment: str, opened: datetime, now: datetime) -> dict:
    """Gather aggregated logs, deployments and edge volume around an episode.

    :param aws: boto3 session.
    :param environment: ``production`` or ``staging``.
    :param opened: When the episode began.
    :param now: Observation time.
    :return: JSON-serializable evidence; staging has no readable web logs here.
    """
    if environment != "production":
        return {"not_collected": "Staging web logs are not readable by this investigator"}
    window = (opened - BEFORE, min(now, opened + AFTER))
    client = aws.client("logs")
    LOG.info("Reading logs from %s to %s", *window)
    return {
        "window": [window[0].isoformat(), window[1].isoformat()],
        "environments": {n: _environment(client, n, window) for n in ENVIRONMENTS},
        "observer_exceptions": _summary(
            client, OBSERVER_GROUP, window, lambda x: {"outcomes": summarize_observer(x)}
        ),
        "deployment_events": _deployment_events(aws.client("elasticbeanstalk"), window),
        "edge_per_minute": _edge_requests(aws.client("cloudwatch"), window),
    }
