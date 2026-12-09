"""ADK BasePlugin capturing Intent vs. Outcome logs, OTel spans, and guided error recovery."""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass
from typing import Any

from google.adk.agents.base_agent import BaseAgent
from google.adk.agents.callback_context import CallbackContext
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from google.adk.plugins.base_plugin import BasePlugin
from google.adk.tools.base_tool import BaseTool
from google.adk.tools.tool_context import ToolContext
from opentelemetry.trace import Span, Status, StatusCode

from inkflow.observability.logging import get_logger
from inkflow.observability.pii_redactor import PIIRedactor, get_pii_redactor
from inkflow.observability.tracing import get_tracer
from inkflow.schemas.errors import ErrorCode, build_guided_error


@dataclass
class _ExecutionRecord:
    """Tracks an in-flight intent so the matching outcome captures delta & latency."""

    correlation_id: str
    intended_action: str
    started_monotonic: float
    span: Span | None = None


class IntentOutcomeObservabilityPlugin(BasePlugin):
    """Global ADK plugin that logs Intent BEFORE and Outcome AFTER every execution step.

    Capabilities:
    1. Emits structured JSON ``event_type="intent"`` before agent, model, and tool calls.
    2. Emits correlated ``event_type="outcome"`` after completion with ``latency_ms``,
       ``outcome_status``, and ``intent_matched_outcome`` verification.
    3. Opens linked OpenTelemetry spans across agents, models, and tools.
    4. Actively scrubs PII from arguments and outputs before logging or tracing.
    5. Catches unhandled tool exceptions in ``on_tool_error_callback`` and converts them
       into guided ``ToolErrorResponse`` payloads for LLM self-recovery.
    """

    def __init__(
        self,
        *,
        redactor: PIIRedactor | None = None,
        logger: Any | None = None,
    ) -> None:
        super().__init__(name="inkflow_intent_outcome_observability")
        self._redactor = redactor or get_pii_redactor()
        self._logger = logger or get_logger("inkflow.observability")
        self._tracer = get_tracer("inkflow.plugin")
        self._inflight_agents: dict[str, _ExecutionRecord] = {}
        self._inflight_models: dict[str, _ExecutionRecord] = {}
        self._inflight_tools: dict[str, _ExecutionRecord] = {}

    @staticmethod
    def _context_key(ctx: Any, suffix: str) -> str:
        invocation_id = getattr(ctx, "invocation_id", "unknown_inv")
        agent_name = getattr(ctx, "agent_name", "unknown_agent")
        return f"{invocation_id}:{agent_name}:{suffix}"

    async def before_agent_callback(
        self,
        *,
        agent: BaseAgent,
        callback_context: CallbackContext,
    ) -> Any:
        """Record agent execution intent and start a linked OpenTelemetry span."""
        correlation_id = f"agt-{uuid.uuid4().hex[:10]}"
        agent_name = getattr(agent, "name", "unnamed_agent")
        key = self._context_key(callback_context, agent_name)

        span = self._tracer.start_span(f"inkflow.agent.{agent_name}")
        span.set_attribute("inkflow.correlation_id", correlation_id)
        span.set_attribute("inkflow.agent.name", agent_name)
        span.set_attribute("inkflow.invocation_id", str(getattr(callback_context, "invocation_id", "")))

        self._inflight_agents[key] = _ExecutionRecord(
            correlation_id=correlation_id,
            intended_action=f"execute_agent:{agent_name}",
            started_monotonic=time.perf_counter(),
            span=span,
        )

        self._logger.info(
            "agent_intent_recorded",
            event_type="intent",
            correlation_id=correlation_id,
            agent_name=agent_name,
            intended_action=f"execute_agent:{agent_name}",
            invocation_id=getattr(callback_context, "invocation_id", None),
        )
        return None

    async def after_agent_callback(
        self,
        *,
        agent: BaseAgent,
        callback_context: CallbackContext,
    ) -> Any:
        """Record agent completion outcome linked to its prior intent record."""
        agent_name = getattr(agent, "name", "unnamed_agent")
        key = self._context_key(callback_context, agent_name)
        record = self._inflight_agents.pop(key, None)

        latency_ms = (
            round((time.perf_counter() - record.started_monotonic) * 1000, 2)
            if record
            else 0.0
        )
        correlation_id = record.correlation_id if record else f"agt-{uuid.uuid4().hex[:10]}"

        if record and record.span is not None:
            record.span.set_attribute("inkflow.latency_ms", latency_ms)
            record.span.set_attribute("inkflow.outcome_status", "success")
            record.span.end()

        self._logger.info(
            "agent_outcome_recorded",
            event_type="outcome",
            correlation_id=correlation_id,
            agent_name=agent_name,
            intended_action=record.intended_action if record else f"execute_agent:{agent_name}",
            outcome_status="success",
            intent_matched_outcome=True,
            latency_ms=latency_ms,
        )
        return None

    async def before_model_callback(
        self,
        *,
        callback_context: CallbackContext,
        llm_request: LlmRequest,
    ) -> LlmResponse | None:
        """Record model invocation intent (including selected Flash/Pro model name)."""
        correlation_id = f"mdl-{uuid.uuid4().hex[:10]}"
        model_name = str(getattr(llm_request, "model", "unknown_model"))
        key = self._context_key(callback_context, "model")

        span = self._tracer.start_span(f"inkflow.model.{model_name}")
        span.set_attribute("inkflow.correlation_id", correlation_id)
        span.set_attribute("gen_ai.request.model", model_name)

        self._inflight_models[key] = _ExecutionRecord(
            correlation_id=correlation_id,
            intended_action=f"invoke_model:{model_name}",
            started_monotonic=time.perf_counter(),
            span=span,
        )

        self._logger.info(
            "model_intent_recorded",
            event_type="intent",
            correlation_id=correlation_id,
            agent_name=getattr(callback_context, "agent_name", "unknown"),
            model_name=model_name,
            intended_action=f"invoke_model:{model_name}",
            message_count=len(getattr(llm_request, "contents", []) or []),
        )
        return None

    async def after_model_callback(
        self,
        *,
        callback_context: CallbackContext,
        llm_response: LlmResponse,
    ) -> LlmResponse | None:
        """Record model response outcome linked to the prior model intent."""
        key = self._context_key(callback_context, "model")
        record = self._inflight_models.pop(key, None)

        latency_ms = (
            round((time.perf_counter() - record.started_monotonic) * 1000, 2)
            if record
            else 0.0
        )
        correlation_id = record.correlation_id if record else f"mdl-{uuid.uuid4().hex[:10]}"
        has_error = bool(getattr(llm_response, "error_code", None))
        outcome_status = "error" if has_error else "success"

        if record and record.span is not None:
            record.span.set_attribute("inkflow.latency_ms", latency_ms)
            record.span.set_attribute("inkflow.outcome_status", outcome_status)
            if has_error:
                record.span.set_status(
                    Status(StatusCode.ERROR, str(getattr(llm_response, "error_message", "error")))
                )
            record.span.end()

        self._logger.info(
            "model_outcome_recorded",
            event_type="outcome",
            correlation_id=correlation_id,
            agent_name=getattr(callback_context, "agent_name", "unknown"),
            intended_action=record.intended_action if record else "invoke_model",
            outcome_status=outcome_status,
            intent_matched_outcome=not has_error,
            latency_ms=latency_ms,
        )
        return None

    async def before_tool_callback(
        self,
        *,
        tool: BaseTool,
        tool_args: dict[str, Any],
        tool_context: ToolContext,
    ) -> dict[str, Any] | None:
        """Log scrubbed tool intent BEFORE execution and start a tool span."""
        tool_name = getattr(tool, "name", str(tool))
        correlation_id = f"tl-{uuid.uuid4().hex[:10]}"
        key = self._context_key(tool_context, tool_name)
        sanitized_args = self._redactor.redact_mapping(tool_args)

        span = self._tracer.start_span(f"inkflow.tool.{tool_name}")
        span.set_attribute("inkflow.correlation_id", correlation_id)
        span.set_attribute("inkflow.tool.name", tool_name)

        self._inflight_tools[key] = _ExecutionRecord(
            correlation_id=correlation_id,
            intended_action=f"call_tool:{tool_name}",
            started_monotonic=time.perf_counter(),
            span=span,
        )

        self._logger.info(
            "tool_intent_recorded",
            event_type="intent",
            correlation_id=correlation_id,
            agent_name=getattr(tool_context, "agent_name", "unknown"),
            tool_name=tool_name,
            intended_action=f"call_tool:{tool_name}",
            tool_args=sanitized_args,
        )
        return None

    async def after_tool_callback(
        self,
        *,
        tool: BaseTool,
        tool_args: dict[str, Any],
        tool_context: ToolContext,
        result: Any,
    ) -> Any:
        """Log scrubbed tool outcome AFTER execution and compare against recorded intent."""
        tool_name = getattr(tool, "name", str(tool))
        key = self._context_key(tool_context, tool_name)
        record = self._inflight_tools.pop(key, None)

        latency_ms = (
            round((time.perf_counter() - record.started_monotonic) * 1000, 2)
            if record
            else 0.0
        )
        correlation_id = record.correlation_id if record else f"tl-{uuid.uuid4().hex[:10]}"

        result_status = (
            result.get("status", "success") if isinstance(result, dict) else "success"
        )
        intent_matched = result_status in {"success", "published", "scheduled"}

        if record and record.span is not None:
            record.span.set_attribute("inkflow.latency_ms", latency_ms)
            record.span.set_attribute("inkflow.outcome_status", str(result_status))
            record.span.set_attribute("inkflow.intent_matched_outcome", intent_matched)
            if result_status == "error":
                record.span.set_status(Status(StatusCode.ERROR, str(result.get("error_code", ""))))
            record.span.end()

        self._logger.info(
            "tool_outcome_recorded",
            event_type="outcome",
            correlation_id=correlation_id,
            agent_name=getattr(tool_context, "agent_name", "unknown"),
            tool_name=tool_name,
            intended_action=record.intended_action if record else f"call_tool:{tool_name}",
            outcome_status=result_status,
            intent_matched_outcome=intent_matched,
            latency_ms=latency_ms,
            result_summary=self._redactor.redact_mapping(result),
        )
        return None

    async def on_tool_error_callback(
        self,
        *,
        tool: BaseTool,
        tool_args: dict[str, Any],
        tool_context: ToolContext,
        error: Exception,
    ) -> dict[str, Any] | None:
        """Convert unexpected tool exceptions into structured guided LLM recovery responses."""
        tool_name = getattr(tool, "name", str(tool))
        key = self._context_key(tool_context, tool_name)
        record = self._inflight_tools.pop(key, None)
        correlation_id = record.correlation_id if record else f"tl-{uuid.uuid4().hex[:10]}"
        latency_ms = (
            round((time.perf_counter() - record.started_monotonic) * 1000, 2)
            if record
            else 0.0
        )

        if record and record.span is not None:
            record.span.record_exception(error)
            record.span.set_status(Status(StatusCode.ERROR, str(error)))
            record.span.end()

        scrubbed_error = self._redactor.redact_text(str(error)).redacted_text
        self._logger.error(
            "tool_error_recovered",
            event_type="outcome",
            correlation_id=correlation_id,
            tool_name=tool_name,
            intended_action=record.intended_action if record else f"call_tool:{tool_name}",
            outcome_status="error",
            intent_matched_outcome=False,
            latency_ms=latency_ms,
            error_type=type(error).__name__,
            error_message=scrubbed_error,
        )

        return build_guided_error(
            error_code=ErrorCode.INTERNAL_TOOL_ERROR,
            message=f"Tool '{tool_name}' encountered an unexpected runtime error: {scrubbed_error}.",
            recovery_instructions=(
                f"Verify all arguments passed to '{tool_name}' and retry once with simplified "
                "inputs. If the error persists, summarize the failure for the user without "
                "fabricating tool output."
            ),
            retryable=True,
            suggested_next_tool=tool_name,
            details={"correlation_id": correlation_id, "error_type": type(error).__name__},
        )
