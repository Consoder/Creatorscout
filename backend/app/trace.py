"""OpenTelemetry. Off unless OTEL_EXPORTER_OTLP_ENDPOINT (the standard setting) names a collector.

FastAPI writes a span for each request. This adds one for each call to an outside service and for each job, and removes
search words from addresses before anything leaves the server.
"""
import os

from opentelemetry import trace

tracer = trace.get_tracer("creatorscout")  # does nothing until a provider is set up


def settings() -> dict:
    if not (os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT") or os.environ.get("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT")):
        return {"tracing": False, "metrics": False, "logs": False, "auto_configure": False}
    provider = private_provider()
    trace.set_tracer_provider(provider)
    # Logs stay off: they would carry the text of errors and the values people typed.
    return {"tracer_provider": provider, "auto_configure": True, "logs": False, "exclude": lambda scope: scope.get("path") in ("/api/health", "/api/metrics")}


def private_provider():
    from opentelemetry.sdk.resources import Resource
    from opentelemetry.sdk.trace import SpanProcessor, TracerProvider

    class NoSearchWords(SpanProcessor):
        def on_start(self, span, parent_context=None):
            if "url.query" in (span.attributes or {}):
                span.set_attribute("url.query", "removed")
    provider = TracerProvider(resource=Resource.create({"service.name": os.environ.get("OTEL_SERVICE_NAME", "creatorscout-api")}))
    provider.add_span_processor(NoSearchWords())
    return provider
