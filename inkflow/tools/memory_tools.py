"""Long-term editorial memory retrieval tool backed by persistent vector memory."""

from __future__ import annotations

from typing import Any

from google.adk.tools.tool_context import ToolContext
from pydantic import ValidationError

from inkflow.memory.memory_service import get_local_vector_memory_service
from inkflow.schemas.errors import build_validation_error
from inkflow.schemas.models import (
    EditorialMemoryEntry,
    EditorialMemoryOutput,
    EditorialMemoryQueryInput,
)


def recall_editorial_memory(
    query: str,
    user_id: str = "default_author",
    top_k: int = 5,
    tool_context: ToolContext | None = None,
) -> dict[str, Any]:
    """Recall past author style preferences, formatting rules, and approved editorial facts.

    Queries the persistent cross-session editorial vector memory store (PII-scrubbed)
    to personalize outlines and drafts across conversations without asking the author
    to repeat standing preferences.

    Args:
        query: Natural-language description of what editorial preference or prior
            context to recall (2-200 characters), e.g. ``"preferred code language and tone"``.
        user_id: Logical author identifier scoping the memory lookup (defaults to
            ``"default_author"`` or the active ADK session user if present).
        top_k: Maximum number of matching memory snippets to return (integer 1-15,
            defaults to 5).
        tool_context: Optional ADK runtime ``ToolContext`` automatically injected by
            ADK (hidden from LLM tool schema).

    Returns:
        Dictionary conforming to ``EditorialMemoryOutput`` containing ranked,
        PII-scrubbed ``memories``, or a guided ``ToolErrorResponse`` on invalid input.
    """
    resolved_user_id = user_id
    if tool_context is not None:
        inv_ctx = getattr(tool_context, "_invocation_context", None)
        session = getattr(inv_ctx, "session", None) if inv_ctx else None
        session_user = getattr(session, "user_id", None)
        if session_user and user_id == "default_author":
            resolved_user_id = str(session_user)

    try:
        validated = EditorialMemoryQueryInput.model_validate(
            {
                "query": query,
                "user_id": resolved_user_id,
                "top_k": top_k,
            }
        )
    except ValidationError as exc:
        return build_validation_error(
            tool_name="recall_editorial_memory",
            exc=exc,
            valid_options=["tone preferences", "code examples style", "target audience"],
        )

    memory_service = get_local_vector_memory_service()
    raw_matches = memory_service.query_memories_sync(
        app_name="inkflow",
        user_id=validated.user_id,
        query=validated.query,
        top_k=validated.top_k,
    )

    entries = [
        EditorialMemoryEntry(
            memory_id=item["memory_id"],
            summary=item["summary"],
            category=item["category"],
            similarity_score=item["similarity_score"],
            recorded_at=item["recorded_at"],
        )
        for item in raw_matches
    ]

    output = EditorialMemoryOutput(
        user_id=validated.user_id,
        query=validated.query,
        memories=entries,
    )
    return output.model_dump(mode="json")
