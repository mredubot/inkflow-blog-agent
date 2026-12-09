"""Guided Error Handling models that give the LLM structured recovery instructions."""

from __future__ import annotations

from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError


class ErrorCode(str, Enum):
    """Machine-readable error codes returned by InkFlow tools."""

    INVALID_ARGUMENTS = "INVALID_ARGUMENTS"
    NO_SOURCES_FOUND = "NO_SOURCES_FOUND"
    UNKNOWN_AUDIENCE_PROFILE = "UNKNOWN_AUDIENCE_PROFILE"
    DRAFT_NOT_FOUND = "DRAFT_NOT_FOUND"
    QUALITY_GATE_NOT_PASSED = "QUALITY_GATE_NOT_PASSED"
    UNVERIFIED_CITATIONS = "UNVERIFIED_CITATIONS"
    POLICY_BLOCKED = "POLICY_BLOCKED"
    CONFIRMATION_REQUIRED = "CONFIRMATION_REQUIRED"
    CONFIRMATION_REJECTED = "CONFIRMATION_REJECTED"
    INTERNAL_TOOL_ERROR = "INTERNAL_TOOL_ERROR"


class ToolErrorResponse(BaseModel):
    """Structured error payload instructing the LLM how to recover gracefully."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["error"] = "error"
    error_code: ErrorCode = Field(
        ...,
        description="Categorized error code for deterministic programmatic and LLM handling.",
    )
    message: str = Field(
        ...,
        min_length=5,
        description="Concise human- and LLM-readable explanation of why the call failed.",
    )
    recovery_instructions: str = Field(
        ...,
        min_length=10,
        description="Actionable step-by-step instructions telling the LLM how to self-correct.",
    )
    retryable: bool = Field(
        default=True,
        description="Whether retrying with adjusted arguments or prerequisites can succeed.",
    )
    suggested_next_tool: str | None = Field(
        default=None,
        description="Specific tool name the LLM should invoke next to unblock the workflow.",
    )
    valid_options: list[str] = Field(
        default_factory=list,
        description="Valid enum values, IDs, or query suggestions the LLM can use.",
    )
    details: dict[str, Any] = Field(
        default_factory=dict,
        description="Optional structured field-level diagnostic metadata.",
    )


def build_guided_error(
    *,
    error_code: ErrorCode,
    message: str,
    recovery_instructions: str,
    retryable: bool = True,
    suggested_next_tool: str | None = None,
    valid_options: list[str] | None = None,
    details: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build and serialize a ``ToolErrorResponse`` dictionary for tool return values."""
    payload = ToolErrorResponse(
        error_code=error_code,
        message=message,
        recovery_instructions=recovery_instructions,
        retryable=retryable,
        suggested_next_tool=suggested_next_tool,
        valid_options=valid_options or [],
        details=details or {},
    )
    return payload.model_dump(mode="json")


def build_validation_error(
    *,
    tool_name: str,
    exc: ValidationError,
    valid_options: list[str] | None = None,
) -> dict[str, Any]:
    """Convert a Pydantic ``ValidationError`` into a guided LLM recovery payload."""
    field_issues: list[str] = []
    for err in exc.errors():
        loc = ".".join(str(part) for part in err.get("loc", ()))
        msg = err.get("msg", "invalid value")
        field_issues.append(f"{loc}: {msg}" if loc else msg)

    summary = "; ".join(field_issues) or str(exc)
    return build_guided_error(
        error_code=ErrorCode.INVALID_ARGUMENTS,
        message=f"Tool '{tool_name}' rejected invalid input arguments: {summary}.",
        recovery_instructions=(
            f"Fix the offending parameter(s) ({summary}) so they conform to the strict "
            f"JSON schema of '{tool_name}', then invoke '{tool_name}' again."
        ),
        retryable=True,
        suggested_next_tool=tool_name,
        valid_options=valid_options,
        details={"validation_errors": field_issues},
    )
