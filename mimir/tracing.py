"""Initialize OTLP export in the web worker after Gunicorn forks."""

import os

from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.sdk.trace.sampling import ParentBased, TraceIdRatioBased


def configure_tracing() -> None:
    """Enable trace export when a deployment supplies its collector endpoint."""
    endpoint = os.getenv("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT")
    if not endpoint:
        return
    resource = Resource.create(
        {
            "service.name": "mimir-web",
            "service.version": os.getenv("MIMIR_GIT_REVISION", "unknown"),
            "deployment.environment.name": os.getenv("MIMIR_DEPLOYMENT_ENV", "local"),
        }
    )
    provider = TracerProvider(
        resource=resource, sampler=ParentBased(TraceIdRatioBased(0.05))
    )
    provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=endpoint)))
    trace.set_tracer_provider(provider)
