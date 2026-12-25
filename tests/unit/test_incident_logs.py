"""Log evidence is aggregated so nothing personal reaches the model or a public issue."""

from datetime import UTC, datetime
import json
from unittest.mock import Mock

from botocore.exceptions import ClientError

from scripts.operations import incident_logs as logs

OPENED = datetime(2026, 12, 21, 2, 30, tzinfo=UTC)
ACCESS = [
    '10.0.0.9 - - [21/Dec/2026:02:16:10 +0000] "GET /pips/59/?token=s3cret HTTP/1.1" 503 42 "-" "curl" "203.0.113.7"',
    '10.0.0.9 - - [21/Dec/2026:02:16:40 +0000] "GET / HTTP/1.1" 200 42 "-" "curl" "203.0.113.8"',
]
ERRORS = [
    "2026/12/21 02:30:22 [error] 791111#791111: *52091 connect() failed (111: Connection refused) "
    'while connecting to upstream, client: 203.0.113.7, server: , request: "GET /pips/59/ HTTP/1.1"',
]


def app_line(**fields):
    return "web-1             | " + json.dumps(fields)


APP = [
    app_line(name="mimir.operations", event="http_response", status_code=503, route="health/",
             exception_type="OperationalError", error_location="mimir/health_views.py:10"),
    app_line(name="django.request", levelname="ERROR", message="Service Unavailable: /secret-team"),
    "web-1             | [2026-12-21 02:30:25 +0000] [1] [INFO] Starting gunicorn 23.0.0",
    "web-1             | User: admin@example.com",
]


def test_access_summary_with_requests_counts_statuses_without_identities():
    found = logs.summarize_access(ACCESS)
    assert found["statuses"] == {"200": 1, "503": 1}
    assert found["server_errors_by_minute"] == {"21/Dec/2026:02:16": 1}
    assert found["distinct_clients_with_server_errors"] == 1
    assert not any(t in json.dumps(found) for t in ("203.0.113", "s3cret", "pips/59"))


def test_proxy_errors_with_nginx_lines_keeps_only_the_failure_text():
    found = logs.summarize_proxy_errors(ERRORS)
    assert found == {
        "connect() failed (111: Connection refused) while connecting to upstream": 1
    }


def test_application_summary_with_mixed_lines_keeps_routes_and_lifecycle():
    found = logs.summarize_application(APP)
    assert found["server_errors"] == {
        "503 health/ OperationalError mimir/health_views.py:10": 1
    }
    assert found["errors_by_logger"] == {"django.request: Service Unavailable": 1}
    assert found["lifecycle"] == {"Starting gunicorn": 1}
    assert "admin@example.com" not in json.dumps(found)
    assert "secret-team" not in json.dumps(found)


def test_sanitize_with_identifiers_removes_them():
    text = "i-0abc123def456 at 10.1.2.3 account 411113550285 bob@example.com ?k=v"
    cleaned = logs.sanitize(text)
    for secret in ("i-0abc123def456", "10.1.2.3", "411113550285", "bob@", "k=v"):
        assert secret not in cleaned


def test_collect_logs_with_staging_environment_reads_nothing():
    aws = Mock()
    assert "not_collected" in logs.collect_logs(aws, "staging", OPENED, OPENED)
    aws.client.assert_not_called()


def test_collect_logs_with_missing_log_group_records_the_gap():
    aws = Mock()
    client = aws.client.return_value
    client.get_paginator.return_value.paginate.side_effect = ClientError(
        {"Error": {"Code": "ResourceNotFoundException"}}, "FilterLogEvents"
    )
    client.describe_events.return_value = {"Events": []}
    client.get_metric_statistics.return_value = {"Datapoints": []}
    found = logs.collect_logs(aws, "production", OPENED, datetime(2026, 12, 25, tzinfo=UTC))
    assert found["environments"]["mimir-prod"]["access"] == {
        "unavailable": "ResourceNotFoundException"
    }


def test_observer_summary_with_probe_receipts_counts_states_and_serving_revision():
    lines = [
        json.dumps({"state": "impaired", "error": "ValueError", "request": "abc"}),
        json.dumps({"state": "healthy", "journey": {
            "slot": "mimir-idle", "version": "v-v0.0.86-1", "revision": "v0.0.86"}}),
        "[ERROR] KeyError: 'mimir-prod'",
        "START RequestId: abc",
    ]
    assert logs.summarize_observer(lines) == {
        "impaired: ValueError": 1,
        "healthy: slot=mimir-idle label=v-v0.0.86-1 revision=v0.0.86": 1,
        "KeyError: 'mimir-prod'": 1,
    }


def test_application_errors_with_names_in_the_message_report_the_logger_only():
    lines = [
        app_line(name="methodology.views", levelname="ERROR",
                 message="Error loading dashboard for alice: boom"),
        app_line(name="mimir.middleware", levelname="ERROR",
                 message="[REQUEST_ERROR] GET /playbooks/3/phases/10/ - Exception: x"),
        app_line(name="django.request", levelname="ERROR",
                 message="Internal Server Error: /playbooks/3/phases/10/"),
    ]
    found = logs.summarize_application(lines)
    assert found["errors_by_logger"] == {
        "methodology.views": 1,
        "mimir.middleware": 1,
        "django.request: Internal Server Error": 1,
    }
    assert not any(t in json.dumps(found) for t in ("alice", "phases/10"))
