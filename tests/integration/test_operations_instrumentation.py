"""Exercise the production error boundary using the real Django request stack."""

import logging
from unittest.mock import patch

import pytest
from django.http import HttpRequest, HttpResponse
from django.test import Client, override_settings
from django.urls import path

from mimir import urls


def failing_view(request: HttpRequest) -> HttpResponse:
    raise RuntimeError("private failure detail")


urlpatterns = [path("ops-test/", failing_view)]
handler500 = getattr(urls, "handler500", "django.views.defaults.server_error")


@pytest.mark.django_db
@override_settings(ROOT_URLCONF=__name__, DEBUG=False)
@pytest.mark.parametrize("accept", ["text/html", "application/json"])
def test_exception_with_negotiated_response_emits_one_correlated_event(accept, caplog):
    with caplog.at_level(logging.INFO, logger="mimir.operations"):
        response = Client(raise_request_exception=False).get(
            "/ops-test/", HTTP_ACCEPT=accept
        )

    assert response.status_code == 500
    assert response["X-Request-ID"].encode() in response.content
    assert b"private failure detail" not in response.content
    if accept == "application/json":
        assert response.json()["support_id"] == response["X-Request-ID"]
    else:
        assert b'href="/"' in response.content
    events = [r for r in caplog.records if getattr(r, "event", None) == "http_response"]
    assert len(events) == 1
    assert events[0].support_id == response["X-Request-ID"]
    assert events[0].status_code == 500


@pytest.mark.django_db
@override_settings(ROOT_URLCONF=__name__, DEBUG=False)
def test_exception_with_broken_template_keeps_reference_and_home_link():
    with patch(
        "django.template.backends.django.Template.render", side_effect=RuntimeError
    ):
        response = Client(raise_request_exception=False).get("/ops-test/")
    assert response.status_code == 500
    assert response["X-Request-ID"].encode() in response.content
    assert b'href="/"' in response.content


@pytest.mark.parametrize("sampled", [True, False])
def test_galdr_thread_with_remote_parent_preserves_support_id_and_trace(
    sampled, caplog
):
    from threading import Event

    from django.test import RequestFactory
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import SimpleSpanProcessor
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import (
        InMemorySpanExporter,
    )

    from methodology.services.galdr_engine import GaldrEngine
    from mimir import operations

    provider = TracerProvider()
    exporter = InMemorySpanExporter()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    trace_id = "0" * 31 + "1"
    request = RequestFactory().get(
        "/",
        HTTP_X_REQUEST_ID="worker-test",
        HTTP_TRACEPARENT=f"00-{trace_id}-0000000000000002-0{int(sampled)}",
    )
    done = Event()

    def submit(request):
        GaldrEngine.schedule(42)
        assert done.wait(5)
        return HttpResponse()

    with (
        override_settings(GALDR_EAGER=False),
        patch.object(operations, "tracer", provider.get_tracer("test")),
        patch.object(
            GaldrEngine,
            "_run_scheduled_processing",
            side_effect=lambda *args: done.set(),
        ),
        caplog.at_level(logging.INFO, logger="mimir.operations"),
    ):
        operations.operations_middleware(submit)(request)

    events = [
        r
        for r in caplog.records
        if getattr(r, "event", None) in ("galdr_received", "http_response")
    ]
    assert [r.event for r in events] == ["galdr_received", "http_response"]
    assert all(r.support_id == "worker-test" and r.trace_id == trace_id for r in events)
    assert len({r.span_id for r in events}) == 2
    spans = {span.name: span for span in exporter.get_finished_spans()}
    if sampled:
        assert (
            spans["Galdr processing"].parent.span_id
            == spans["HTTP request"].context.span_id
        )
    else:
        assert not spans


def test_facade_with_active_parent_injects_trace_and_distinct_support_ids():
    import httpx
    from opentelemetry import trace
    from opentelemetry.sdk.trace import TracerProvider

    from mcp_integration.facade.client import _propagate_request_context

    first, second = (httpx.Request("GET", "https://example.invalid") for _ in range(2))
    with TracerProvider().get_tracer("test").start_as_current_span("caller"):
        parent = trace.get_current_span().get_span_context()
        for outbound in (first, second):
            _propagate_request_context(outbound)
            assert outbound.headers["traceparent"].split("-")[1] == format(
                parent.trace_id, "032x"
            )
    assert first.headers["X-Request-ID"] != second.headers["X-Request-ID"]


def test_protected_log_with_application_message_keeps_correlation_and_omits_payload():
    import json

    from mimir import operations

    record = logging.LogRecord(
        "methodology.example",
        logging.ERROR,
        __file__,
        12,
        "private payload %s",
        ("hidden-input",),
        None,
        func="save",
    )
    token = operations.support_context.set("trace-test")
    try:
        event = json.loads(operations.OperationalLogFormatter().format(record))
    finally:
        operations.support_context.reset(token)
    assert event["support_id"] == "trace-test"
    assert event["logger"] == "methodology.example" and event["function"] == "save"
    assert event["event"] == "application_log"
    assert "hidden-input" not in str(event)
