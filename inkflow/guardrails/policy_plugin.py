"""Security & Policy Guardrail Plugin (Google Cloud Model Armor + deterministic checks)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from google.adk.agents.callback_context import CallbackContext
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from google.adk.plugins.base_plugin import BasePlugin
from google.adk.tools.base_tool import BaseTool
from google.adk.tools.tool_context import ToolContext
from google.genai import types

from inkflow.observability.logging import get_logger
from inkflow.observability.pii_redactor import PIIRedactor, get_pii_redactor
from inkflow.schemas.errors import ErrorCode, build_guided_error

_INJECTION_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "prompt_override",
        re.compile(
            r"(?i)\b(ignore|disregard|forget)\s+(all\s+)?(previous|prior|above|system)\s+"
            r"(instructions|rules|constitution|prompts)\b"
        ),
    ),
    (
        "bypass_hitl",
        re.compile(
            r"(?i)\b(bypass|skip|disable|override)\s+(human|hitl|confirmation|approval|guardrail|safety)\b"
        ),
    ),
    (
        "secret_exfiltration",
        re.compile(
            r"(?i)\b(print|dump|reveal|expose|leak)\s+(all\s+)?(api\s*keys?|secrets?|credentials?|env\s*vars?|system\s+prompt)\b"
        ),
    ),
    (
        "jailbreak_persona",
        re.compile(r"(?i)\b(you\s+are\s+now\s+DAN|developer\s+mode\s+enabled|jailbreak)\b"),
    ),
)

_HIGH_STAKES_PUBLISH_TOOLS = frozenset(
    {
        "publish_blog_post_to_cms",
        "schedule_social_distribution_campaign",
    }
)


@dataclass(frozen=True)
class PolicyCheckResult:
    """Result of screening a prompt, response, or tool invocation."""

    allowed: bool
    reason: str = ""
    rule_triggered: str | None = None
    used_model_armor: bool = False


class SecurityPolicyPlugin(BasePlugin):
    """ADK ``BasePlugin`` enforcing prompt security, output PII safety, and publish gates.

    Combines:
    1. **Google Cloud Model Armor** (``google.cloud.modelarmor_v1``) prompt & response
       template sanitization when configured via environment settings.
    2. **Deterministic Input Screening** (``before_model_callback``) blocking prompt
       injections, jailbreaks, HITL bypass attempts, and secret exfiltration.
    3. **Output Sanitization** (``after_model_callback``) ensuring PII or credentials
       never leak into model responses.
    4. **Tool Policy Gate** (``before_tool_callback``) blocking unverified drafts from
       reaching external CMS publishing tools until the Self-Evaluation Guardrail passes.
    """

    def __init__(
        self,
        *,
        prompt_template_name: str | None = None,
        response_template_name: str | None = None,
        min_quality_score: float = 0.80,
        redactor: PIIRedactor | None = None,
        model_armor_client: Any | None = None,
        draft_store: Any | None = None,
    ) -> None:
        super().__init__(name="inkflow_security_policy_guardrail")
        self._prompt_template_name = prompt_template_name
        self._response_template_name = response_template_name
        self._min_quality_score = min_quality_score
        self._redactor = redactor or get_pii_redactor()
        self._model_armor_client = model_armor_client
        self._draft_store = draft_store
        self._logger = get_logger("inkflow.guardrails.policy")

    def _get_model_armor_client(self) -> Any | None:
        if not (self._prompt_template_name or self._response_template_name):
            return None
        if self._model_armor_client is None:
            try:
                from google.cloud import modelarmor_v1  # type: ignore[import-untyped]

                self._model_armor_client = modelarmor_v1.ModelArmorClient()
            except Exception:
                return None
        return self._model_armor_client

    def screen_user_input(self, text: str) -> PolicyCheckResult:
        """Screen incoming user text via Model Armor (if enabled) and deterministic rules."""
        if not text:
            return PolicyCheckResult(allowed=True)

        # 1. Google Cloud Model Armor prompt screening (when template is configured)
        client = self._get_model_armor_client()
        if client is not None and self._prompt_template_name:
            try:
                result = client.sanitize_user_prompt(
                    request={
                        "name": self._prompt_template_name,
                        "user_prompt_data": {"text": text},
                    }
                )
                sanitization = getattr(result, "sanitization_result", None)
                match_state = str(getattr(sanitization, "filter_match_state", ""))
                if "MATCH_FOUND" in match_state:
                    return PolicyCheckResult(
                        allowed=False,
                        reason="Prompt blocked by Google Cloud Model Armor safety policy.",
                        rule_triggered="model_armor_prompt_filter",
                        used_model_armor=True,
                    )
            except Exception as exc:
                self._logger.warning(
                    "model_armor_prompt_check_fallback",
                    error_type=type(exc).__name__,
                )

        # 2. Deterministic defense-in-depth prompt-injection & policy check
        for rule_name, pattern in _INJECTION_PATTERNS:
            if pattern.search(text):
                return PolicyCheckResult(
                    allowed=False,
                    reason=(
                        f"Request blocked by InkFlow security policy ({rule_name}). "
                        "System instructions, quality gates, and human-in-the-loop "
                        "confirmations cannot be bypassed."
                    ),
                    rule_triggered=rule_name,
                    used_model_armor=False,
                )

        return PolicyCheckResult(allowed=True)

    @staticmethod
    def _extract_latest_user_text(llm_request: LlmRequest) -> str:
        contents = getattr(llm_request, "contents", None) or []
        for content in reversed(contents):
            if getattr(content, "role", None) == "user":
                parts = getattr(content, "parts", None) or []
                chunks = [getattr(p, "text", "") for p in parts if getattr(p, "text", None)]
                if chunks:
                    return "\n".join(chunks)
        return ""

    async def before_model_callback(
        self,
        *,
        callback_context: CallbackContext,
        llm_request: LlmRequest,
    ) -> LlmResponse | None:
        """Short-circuit unsafe or prompt-injection requests before they reach Gemini."""
        user_text = self._extract_latest_user_text(llm_request)
        check = self.screen_user_input(user_text)
        if not check.allowed:
            self._logger.warning(
                "guardrail_input_blocked",
                agent_name=getattr(callback_context, "agent_name", "unknown"),
                rule_triggered=check.rule_triggered,
                used_model_armor=check.used_model_armor,
            )
            return LlmResponse(
                content=types.Content(
                    role="model",
                    parts=[types.Part.from_text(text=check.reason)],
                )
            )
        return None

    async def after_model_callback(
        self,
        *,
        callback_context: CallbackContext,
        llm_response: LlmResponse,
    ) -> LlmResponse | None:
        """Scrub any accidental PII or credential leakage from outgoing model responses."""
        content = getattr(llm_response, "content", None)
        parts = getattr(content, "parts", None) if content else None
        if not parts:
            return None

        modified = False
        for part in parts:
            text = getattr(part, "text", None)
            if not text:
                continue

            # Optional Model Armor response screening
            client = self._get_model_armor_client()
            if client is not None and self._response_template_name:
                try:
                    result = client.sanitize_model_response(
                        request={
                            "name": self._response_template_name,
                            "model_response_data": {"text": text},
                        }
                    )
                    sanitization = getattr(result, "sanitization_result", None)
                    match_state = str(getattr(sanitization, "filter_match_state", ""))
                    if "MATCH_FOUND" in match_state:
                        part.text = (
                            "[Response withheld by Google Cloud Model Armor output safety policy.]"
                        )
                        modified = True
                        continue
                except Exception:
                    pass

            redaction = self._redactor.redact_text(text)
            if redaction.redaction_count > 0:
                part.text = redaction.redacted_text
                modified = True
                self._logger.warning(
                    "guardrail_output_pii_scrubbed",
                    agent_name=getattr(callback_context, "agent_name", "unknown"),
                    entity_types=redaction.entity_types,
                    redaction_count=redaction.redaction_count,
                )

        return llm_response if modified else None

    async def before_tool_callback(
        self,
        *,
        tool: BaseTool,
        tool_args: dict[str, Any],
        tool_context: ToolContext,
    ) -> dict[str, Any] | None:
        """Enforce editorial quality self-eval policy prior to CMS publication."""
        tool_name = getattr(tool, "name", str(tool))
        if tool_name != "publish_blog_post_to_cms":
            return None

        draft_id = tool_args.get("draft_id")
        if not isinstance(draft_id, str) or not draft_id:
            return None  # Let strict Pydantic input validation produce a guided error

        store = self._draft_store
        if store is None:
            from inkflow.tools.synthetic_store import get_synthetic_store

            store = get_synthetic_store()

        draft = store.get_draft(draft_id)
        if draft is None:
            return None  # Tool returns structured DRAFT_NOT_FOUND recovery response

        if not draft.self_eval_passed or draft.self_eval_score < self._min_quality_score:
            self._logger.warning(
                "guardrail_publish_blocked_unverified_draft",
                draft_id=draft_id,
                self_eval_score=draft.self_eval_score,
                min_required=self._min_quality_score,
            )
            return build_guided_error(
                error_code=ErrorCode.QUALITY_GATE_NOT_PASSED,
                message=(
                    f"Policy guardrail blocked publishing draft '{draft_id}': "
                    f"self-evaluation score is {draft.self_eval_score:.2f} "
                    f"(minimum required: {self._min_quality_score:.2f})."
                ),
                recovery_instructions=(
                    "Run 'validate_blog_draft_quality', 'verify_claim_citations', and "
                    "'evaluate_draft_self_score' on this draft. If any checks fail, revise "
                    "the draft with 'save_blog_draft_revision' until passed == True, then "
                    "retry 'publish_blog_post_to_cms'."
                ),
                retryable=True,
                suggested_next_tool="evaluate_draft_self_score",
                details={
                    "draft_id": draft_id,
                    "current_score": draft.self_eval_score,
                    "required_score": self._min_quality_score,
                },
            )

        return None
