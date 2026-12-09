"""Tests for Category 4: Observability & Tracing (JSON logs, Intent/Outcome, OTel, PII)."""

from __future__ import annotations

import io
import json
from types import SimpleNamespace

import pytest
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from inkflow.observability.logging import configure_structured_logging, get_logger
from inkflow.observability.pii_redactor import PIIRedactor
from inkflow.observability.plugin import IntentOutcomeObservabilityPlugin
from inkflow.observability.tracing import configure_tracing, start_agent_span


def test_pii_redactor_scrubs_emails_phones_ssn_cards_and_api_keys() -> None:
    """PIIRedactor scrubs all sensitive PII and credential patterns deterministically."""
    redactor = PIIRedactor(enable_cloud_dlp=False)
    sample = (
        "Contact alex.rivera@example.org or (415) 555-0192. "
        "SSN 123-45-6789, IP 192.168.1.44, token Bearer eyJhbGciOiJIUzI1NiJ9.abc.def, "
        "synthetic card 4111-1111-1111-1111, synthetic key sk-1234567890abcdef123456."
    )
    result = redactor.redact_text(sample)
    assert result.redaction_count >= 7
    assert "alex.rivera@example.org" not in result.redacted_text
    assert "555-0192" not in result.redacted_text
    assert "123-45-6789" not in result.redacted_text
    assert "4111-1111-1111-1111" not in result.redacted_text
    assert "sk-1234567890abcdef123456" not in result.redacted_text
    assert "[REDACTED_EMAIL_ADDRESS]" in result.redacted_text
    assert "[REDACTED_CREDIT_CARD_NUMBER]" in result.redacted_text
    assert "[REDACTED_API_KEY]" in result.redacted_text


def test_pii_redactor_delegates_to_cloud_dlp_when_configured() -> None:
    """When enabled with a GCP project, PIIRedactor invokes Cloud DLP deidentify_content."""
    calls: list[dict] = []

    class FakeDlpClient:
        def deidentify_content(self, *, request: dict):
            calls.append(request)
            text = request["item"]["value"].replace("Alice Smith", "[PERSON_NAME]")
            return SimpleNamespace(item=SimpleNamespace(value=text))

    redactor = PIIRedactor(
        project_id="synthetic-demo-proj",
        enable_cloud_dlp=True,
        dlp_client=FakeDlpClient(),
    )
    res = redactor.redact_text("Author Alice Smith submitted alice@example.com.")
    assert res.used_cloud_dlp is True
    assert len(calls) == 1
    assert "[PERSON_NAME]" in res.redacted_text
    assert "[REDACTED_EMAIL_ADDRESS]" in res.redacted_text


@pytest.mark.asyncio
async def test_intent_outcome_plugin_emits_correlated_json_logs_and_otel_spans() -> None:
    """Verify structured JSON logs, PII scrubbing, trace linking, and intent-vs-outcome."""
    exporter = InMemorySpanExporter()
    configure_tracing(
        service_name="inkflow-test",
        custom_exporter=exporter,
        force_reconfigure=True,
    )

    log_stream = io.StringIO()
    configure_structured_logging(
        log_level="INFO",
        service_name="inkflow-test",
        project_id="demo-project",
        stream=log_stream,
        force_reconfigure=True,
    )

    plugin = IntentOutcomeObservabilityPlugin(logger=get_logger("inkflow.test.obs"))
    fake_tool = SimpleNamespace(name="search_verified_topic_sources")
    fake_ctx = SimpleNamespace(invocation_id="inv-777", agent_name="topic_researcher_agent")

    with start_agent_span("inkflow.request", attributes={"inkflow.session_id": "sess-01"}):
        await plugin.before_tool_callback(
            tool=fake_tool,  # type: ignore[arg-type]
            tool_args={
                "topic_query": "agentops contact secret@example.com",
                "api_key": "never-log-this",
            },
            tool_context=fake_ctx,  # type: ignore[arg-type]
        )
        await plugin.after_tool_callback(
            tool=fake_tool,  # type: ignore[arg-type]
            tool_args={"topic_query": "agentops"},
            tool_context=fake_ctx,  # type: ignore[arg-type]
            result={"status": "success", "total_matches": 2},
        )

    lines = [line for line in log_stream.getvalue().splitlines() if line.strip()]
    assert len(lines) == 2
    intent_log = json.loads(lines[0])
    outcome_log = json.loads(lines[1])

    assert intent_log["event_type"] == "intent"
    assert outcome_log["event_type"] == "outcome"
    assert intent_log["correlation_id"] == outcome_log["correlation_id"]
    assert outcome_log["intent_matched_outcome"] is True
    assert "latency_ms" in outcome_log
    assert intent_log["severity"] == "INFO"
    assert "trace_id" in intent_log and "span_id" in intent_log

    # Ensure PII and sensitive key values were scrubbed from JSON logs
    raw_log_dump = log_stream.getvalue()
    assert "secret@example.com" not in raw_log_dump
    assert "never-log-this" not in raw_log_dump
    assert "[REDACTED_SECRET]" in raw_log_dump

    # Verify linked OpenTelemetry spans
    spans = exporter.get_finished_spans()
    span_names = {s.name for s in spans}
    assert "inkflow.request" in span_names
    assert "inkflow.tool.search_verified_topic_sources" in span_names


@pytest.mark.asyncio
async def test_observability_plugin_recovers_unexpected_tool_exception() -> None:
    """on_tool_error_callback returns a guided recovery response instead of crashing."""
    plugin = IntentOutcomeObservabilityPlugin()
    fake_tool = SimpleNamespace(name="search_verified_topic_sources")
    fake_ctx = SimpleNamespace(invocation_id="inv-err", agent_name="topic_researcher_agent")

    recovery = await plugin.on_tool_error_callback(
        tool=fake_tool,  # type: ignore[arg-type]
        tool_args={"topic_query": "test"},
        tool_context=fake_ctx,  # type: ignore[arg-type]
        error=RuntimeError("Transient upstream timeout for user@example.com"),
    )
    assert recovery is not None
    assert recovery["status"] == "error"
    assert recovery["error_code"] == "INTERNAL_TOOL_ERROR"
    assert "user@example.com" not in recovery["message"]
    assert recovery["suggested_next_tool"] == "search_verified_topic_sources"
