"""OpenTelemetry distributed tracing setup for InkFlow.

Configures a ``TracerProvider`` that links spans across the full request lifecycle
(Coordinator -> Parallel Research -> Outline -> Draft -> Critique Loop -> Tools ->
Async Memory Consolidation) and exports to Google Cloud Trace, OTLP HTTP, or an
in-memory span exporter during automated tests.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import (
    BatchSpanProcessor,
    ConsoleSpanExporter,
    SimpleSpanProcessor,
    SpanExporter,
)
from opentelemetry.trace import Span, SpanKind, Status, StatusCode, Tracer

_TRACING_CONFIGURED = False


def configure_tracing(
    *,
    service_name: str = "inkflow-blog-agent",
    service_version: str = "1.0.0",
    environment: str = "local",
    google_cloud_project: str | None = None,
    enable_cloud_trace: bool = False,
    otlp_endpoint: str | None = None,
    custom_exporter: SpanExporter | None = None,
    force_reconfigure: bool = False,
) -> TracerProvider:
    """Initialize OpenTelemetry distributed tracing with appropriate span exporters.

    Args:
        service_name: Logical service name attached to OpenTelemetry ``Resource``.
        service_version: Semantic version string for release correlation.
        environment: Deployment environment (``local``, ``staging``, ``production``).
        google_cloud_project: GCP project ID for Cloud Trace export.
        enable_cloud_trace: When ``True``, attaches ``CloudTraceSpanExporter``.
        otlp_endpoint: Optional OTLP HTTP collector URL for Jaeger/Grafana/Cloud Ops.
        custom_exporter: Optional exporter (e.g., ``InMemorySpanExporter`` in unit tests).
        force_reconfigure: Replaces existing provider when explicitly requested in tests.

    Returns:
        Configured OpenTelemetry ``TracerProvider``.
    """
    global _TRACING_CONFIGURED

    if _TRACING_CONFIGURED and not force_reconfigure:
        provider = trace.get_tracer_provider()
        if isinstance(provider, TracerProvider):
            return provider

    resource = Resource.create(
        {
            "service.name": service_name,
            "service.version": service_version,
            "deployment.environment": environment,
        }
    )
    provider = TracerProvider(resource=resource)

    if custom_exporter is not None:
        provider.add_span_processor(SimpleSpanProcessor(custom_exporter))
    else:
        exporter_attached = False
        if enable_cloud_trace and google_cloud_project:
            try:
                from opentelemetry.exporter.cloud_trace import (  # type: ignore[import-untyped]
                    CloudTraceSpanExporter,
                )

                provider.add_span_processor(
                    BatchSpanProcessor(CloudTraceSpanExporter(project_id=google_cloud_project))
                )
                exporter_attached = True
            except Exception:
                exporter_attached = False

        if otlp_endpoint:
            try:
                from opentelemetry.exporter.otlp.proto.http.trace_exporter import (
                    OTLPSpanExporter,
                )

                provider.add_span_processor(
                    BatchSpanProcessor(OTLPSpanExporter(endpoint=otlp_endpoint))
                )
                exporter_attached = True
            except Exception:
                pass

        if not exporter_attached and environment == "debug_console":
            provider.add_span_processor(SimpleSpanProcessor(ConsoleSpanExporter()))

    trace.set_tracer_provider(provider)
    _TRACING_CONFIGURED = True
    return provider


def get_tracer(instrumentation_name: str = "inkflow") -> Tracer:
    """Return an OpenTelemetry ``Tracer`` bound to the active provider."""
    return trace.get_tracer(instrumentation_name)


def get_trace_context_ids() -> tuple[str | None, str | None]:
    """Return ``(trace_id_hex, span_id_hex)`` for the active span, if any."""
    span = trace.get_current_span()
    if span is None:
        return None, None
    ctx = span.get_span_context()
    if ctx is None or not ctx.is_valid:
        return None, None
    return f"{ctx.trace_id:032x}", f"{ctx.span_id:016x}"


@contextmanager
def start_agent_span(
    name: str,
    *,
    attributes: dict[str, Any] | None = None,
    kind: SpanKind = SpanKind.INTERNAL,
) -> Iterator[Span]:
    """Context manager creating a linked OpenTelemetry span with safe error recording."""
    tracer = get_tracer("inkflow.agent")
    with tracer.start_as_current_span(name, kind=kind) as span:
        if attributes:
            for key, value in attributes.items():
                if value is not None:
                    span.set_attribute(key, str(value) if not isinstance(value, (bool, int, float)) else value)
        try:
            yield span
        except Exception as exc:
            span.record_exception(exc)
            span.set_status(Status(StatusCode.ERROR, str(exc)))
            raise
