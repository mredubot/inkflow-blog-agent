"""Human-in-the-Loop (HITL) confirmation criteria for high-stakes publishing tools.

Used directly with ADK ``FunctionTool(..., require_confirmation=...)`` AND paired
with runtime ``tool_context.request_confirmation(...)`` inside publishing tools
under an ADK ``App(..., resumability_config=ResumabilityConfig(is_resumable=True))``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from inkflow.schemas.models import PublishChannel

PUBLIC_CMS_CHANNELS: frozenset[str] = frozenset(
    {
        PublishChannel.PRODUCTION_BLOG.value,
        PublishChannel.NEWSLETTER_FEATURE.value,
    }
)


@dataclass(frozen=True)
class HumanApprovalRecord:
    """Immutable audit record capturing a human editorial approval or rejection."""

    action: str
    target_id: str
    channel: str
    approved: bool
    reviewer_note: str = ""
    decided_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    )


def requires_publish_confirmation(
    draft_id: str,
    channel: str,
    publish_notes: str = "Standard editorial release",
) -> bool:
    """Dynamic ADK ``require_confirmation`` predicate for ``publish_blog_post_to_cms``.

    - Public-facing channels (``production_blog``, ``newsletter_feature``) ALWAYS pause
      for explicit human editorial sign-off before execution.
    - Non-public preview channels (``staging``, ``internal_preview``) can publish
      without blocking human review.
    """
    _ = (draft_id, publish_notes)
    normalized = str(channel).strip().lower()
    return normalized in PUBLIC_CMS_CHANNELS


def requires_social_campaign_confirmation(
    publication_id: str,
    platforms: list[str],
    announcement_copy: str,
    scheduled_iso_utc: str,
) -> bool:
    """Dynamic ADK ``require_confirmation`` predicate for external social campaigns.

    All external social media announcements are irreversible brand communications
    and unconditionally require explicit human approval.
    """
    _ = (publication_id, platforms, announcement_copy, scheduled_iso_utc)
    return True


def evaluate_tool_confirmation(tool_context: Any, *, hint: str, payload: dict[str, Any]) -> str:
    """Inspect or trigger ADK runtime ``tool_context.request_confirmation``.

    Returns:
        - ``"approved"`` if human explicitly confirmed the action.
        - ``"rejected"`` if human explicitly declined the action.
        - ``"pending"`` if confirmation has just been requested and execution must pause.
    """
    if tool_context is None:
        return "pending"

    confirmation = getattr(tool_context, "tool_confirmation", None)
    if confirmation is None:
        request_fn = getattr(tool_context, "request_confirmation", None)
        if callable(request_fn):
            request_fn(hint=hint, payload=payload)
        return "pending"

    if isinstance(confirmation, bool):
        return "approved" if confirmation else "rejected"

    confirmed_flag = getattr(confirmation, "confirmed", None)
    if confirmed_flag is not None:
        return "approved" if bool(confirmed_flag) else "rejected"

    return "approved" if bool(confirmation) else "rejected"
