"""Structured JSON logging formatted for Google Cloud Logging with PII scrubbing."""

from __future__ import annotations

import logging
import sys
from typing import Any

import structlog

from inkflow.observability.pii_redactor import PIIRedactor, get_pii_redactor
from inkflow.observability.tracing import get_trace_context_ids

_LOGGING_CONFIGURED = False


def _add_cloud_logging_severity(
    _logger: Any, method_name: str, event_dict: dict[str, Any]
) -> dict[str, Any]:
    """Map structlog log levels to Google Cloud Logging ``severity`` labels."""
    level_map = {
        "debug": "DEBUG",
        "info": "INFO",
        "warning": "WARNING",
        "warn": "WARNING",
        "error": "ERROR",
        "exception": "ERROR",
        "critical": "CRITICAL",
    }
    event_dict["severity"] = level_map.get(method_name.lower(), "INFO")
    return event_dict


def _inject_otel_trace_context(
    project_id: str | None,
) -> Any:
    """Return a structlog processor linking JSON logs with active OpenTelemetry spans."""

    def _processor(
        _logger: Any, _method_name: str, event_dict: dict[str, Any]
    ) -> dict[str, Any]:
        trace_id, span_id = get_trace_context_ids()
        if trace_id:
            event_dict["trace_id"] = trace_id
            if project_id:
                event_dict["logging.googleapis.com/trace"] = (
                    f"projects/{project_id}/traces/{trace_id}"
                )
        if span_id:
            event_dict["span_id"] = span_id
            event_dict["logging.googleapis.com/spanId"] = span_id
        return event_dict

    return _processor


def _pii_redaction_processor(redactor: PIIRedactor) -> Any:
    """Return a structlog processor scrubbing all PII and secrets prior to JSON serialization."""

    def _processor(
        _logger: Any, _method_name: str, event_dict: dict[str, Any]
    ) -> dict[str, Any]:
        return redactor.redact_mapping(event_dict)

    return _processor


def configure_structured_logging(
    *,
    log_level: str = "INFO",
    service_name: str = "inkflow-blog-agent",
    project_id: str | None = None,
    redactor: PIIRedactor | None = None,
    stream: Any | None = None,
    force_reconfigure: bool = False,
) -> None:
    """Configure ``structlog`` to emit strictly structured, PII-scrubbed JSON logs.

    Args:
        log_level: Standard Python logging level name (e.g., ``INFO``, ``DEBUG``).
        service_name: Service identifier embedded into every JSON log line.
        project_id: Optional GCP project ID for Cloud Logging trace correlation fields.
        redactor: Optional custom ``PIIRedactor`` instance.
        stream: Optional output stream (defaults to ``sys.stdout``; injectable for tests).
        force_reconfigure: Forces processor reconfiguration when called from test suites.
    """
    global _LOGGING_CONFIGURED
    if _LOGGING_CONFIGURED and not force_reconfigure:
        return

    active_redactor = redactor or get_pii_redactor()
    numeric_level = getattr(logging, log_level.upper(), logging.INFO)

    logging.basicConfig(
        format="%(message)s",
        stream=stream or sys.stdout,
        level=numeric_level,
        force=True,
    )

    def _attach_service(
        _logger: Any, _method_name: str, event_dict: dict[str, Any]
    ) -> dict[str, Any]:
        event_dict.setdefault("service", service_name)
        return event_dict

    processors: list[Any] = [
        structlog.contextvars.merge_contextvars,
        structlog.processors.TimeStamper(fmt="iso", utc=True, key="timestamp"),
        _add_cloud_logging_severity,
        _attach_service,
        _inject_otel_trace_context(project_id),
        _pii_redaction_processor(active_redactor),
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
        structlog.processors.JSONRenderer(sort_keys=True),
    ]

    structlog.configure(
        processors=processors,
        wrapper_class=structlog.make_filtering_bound_logger(numeric_level),
        logger_factory=structlog.PrintLoggerFactory(file=stream or sys.stdout),
        cache_logger_on_first_use=False,
    )
    _LOGGING_CONFIGURED = True


def get_logger(name: str = "inkflow") -> Any:
    """Return a structured JSON logger bound with its component name."""
    if not _LOGGING_CONFIGURED:
        configure_structured_logging()
    return structlog.get_logger(name).bind(component=name)
