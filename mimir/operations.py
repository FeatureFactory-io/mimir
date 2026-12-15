"""Bounded operational events at the HTTP and Galdr execution boundaries."""

import json
import logging
import os
import sys
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from uuid import uuid4

from django.http import HttpRequest, HttpResponse, HttpResponseBase, JsonResponse
from django.template.loader import render_to_string
from django.utils.html import format_html
from opentelemetry import trace
from opentelemetry.trace.propagation.tracecontext import TraceContextTextMapPropagator

from mimir.request_local import normalize_request_id

logger = logging.getLogger(__name__)
support_context = ContextVar[str | None]("support_id", default=None)
tracer = trace.get_tracer(__name__)


def _correlation_fields() -> dict[str, str | None]:
    """Read the active span and safe ID on the emitting thread."""
    span = trace.get_current_span().get_span_context()
    return {
        "service": "mimir-web",
        "environment": os.getenv("MIMIR_DEPLOYMENT_ENV", "local"),
        "revision": os.getenv("MIMIR_GIT_REVISION", "unknown"),
        "support_id": support_context.get(),
        "trace_id": format(span.trace_id, "032x") if span.is_valid else None,
        "span_id": format(span.span_id, "016x") if span.is_valid else None,
    }


class OperationalLogFormatter(logging.Formatter):
    """Project existing application logs onto fields suitable for CloudWatch."""

    def format(self, record: logging.LogRecord) -> str:
        """Serialize code location and safe operational fields without message arguments."""
        fields = dict(
            _correlation_fields(),
            logger=record.name,
            level=record.levelname,
            function=record.funcName,
            line=record.lineno,
            event="application_log",
        )
        if record.name == __name__:
            for key in (
                "event",
                "route",
                "status_code",
                "exception_type",
                "error_location",
                "source",
                "outcome",
                "issue_number",
                "pip_id",
            ):
                if hasattr(record, key):
                    fields[key] = getattr(record, key)
        return json.dumps(fields)


def emit_event(event: str, **fields: str | int) -> None:
    """Publish one operational event using the current safe correlation context."""
    logger.info(event, extra={"event": event, **_correlation_fields(), **fields})


def operations_middleware(
    get_response: Callable[[HttpRequest], HttpResponseBase],
) -> Callable[[HttpRequest], HttpResponseBase]:
    """Observe the complete Django stack, including short circuits.

    :param get_response: Next Django handler.
    :return: Handler binding the safe request ID to the response and its telemetry.
    """

    def observe(request: HttpRequest) -> HttpResponseBase:
        identifier = normalize_request_id(request.headers.get("X-Request-ID")) or str(
            uuid4()
        )
        request.request_id = identifier
        parent = TraceContextTextMapPropagator().extract(request.headers)
        token = support_context.set(identifier)
        try:
            with tracer.start_as_current_span(
                "HTTP request",
                context=parent,
                kind=trace.SpanKind.SERVER,
                record_exception=False,
                set_status_on_exception=False,
            ) as span:
                response = get_response(request)
                response["X-Request-ID"] = identifier
                record_response(request, response, span)
                return response
        finally:
            support_context.reset(token)

    return observe


def record_response(
    request: HttpRequest, response: HttpResponseBase, span: trace.Span
) -> None:
    """Record one countable response with a route pattern and safe error location."""
    route = getattr(getattr(request, "resolver_match", None), "route", "") or ""
    span.set_attribute("support_id", request.request_id)
    span.set_attribute("http.route", route)
    span.set_attribute("http.response.status_code", response.status_code)
    if response.status_code >= 500:
        span.set_status(trace.StatusCode.ERROR)
    emit_event(
        "http_response",
        status_code=response.status_code,
        route=route,
        exception_type=getattr(request, "operations_exception", ""),
        error_location=getattr(request, "operations_error_location", ""),
    )


@contextmanager
def worker_observation(
    identifier: str | None, parent: trace.SpanContext, pip_id: int
) -> Iterator[None]:
    """Bind only the correlation ID and parent span inside the Galdr worker."""
    token = support_context.set(normalize_request_id(identifier))
    context = trace.set_span_in_context(trace.NonRecordingSpan(parent))
    try:
        with tracer.start_as_current_span(
            "Galdr processing",
            context=context,
            kind=trace.SpanKind.CONSUMER,
            record_exception=False,
            set_status_on_exception=False,
        ):
            emit_event("galdr_received", pip_id=pip_id)
            yield
    finally:
        support_context.reset(token)


def _capture_error_location(request: HttpRequest) -> None:
    """Record the failing code location without exception arguments or frame locals."""
    error = sys.exception()
    if error is not None:
        request.operations_exception = type(error).__name__
        frame = error.__traceback__
        if frame:
            while frame.tb_next:
                frame = frame.tb_next
            module = frame.tb_frame.f_globals.get("__name__", "")
            request.operations_error_location = (
                f"{module}.{frame.tb_frame.f_code.co_name}:{frame.tb_lineno}"
            )


def server_error(request: HttpRequest) -> HttpResponse:
    """Return the same safe support reference even if templates or the database fail."""
    identifier = normalize_request_id(getattr(request, "request_id", None)) or str(
        uuid4()
    )
    _capture_error_location(request)
    if (
        request.get_preferred_type(["text/html", "application/json"])
        == "application/json"
    ):
        return JsonResponse(
            {"detail": "Something went wrong.", "support_id": identifier}, status=500
        )
    try:
        body = render_to_string("500.html", {"support_id": identifier})
    except Exception:  # noqa: BLE001 - keep the support reference even if rendering fails.
        body = format_html(
            "<h1>Something went wrong</h1><p>Support ID: <code>{}</code></p>"
            '<a href="/">Go back to Home</a>',
            identifier,
        )
    return HttpResponse(body, status=500)
