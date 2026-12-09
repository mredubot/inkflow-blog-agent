"""High-stakes external publishing tools protected by ADK Human-in-the-Loop (HITL) hooks."""

from __future__ import annotations

from typing import Any

from google.adk.tools.tool_context import ToolContext
from pydantic import ValidationError

from inkflow.config.settings import get_settings
from inkflow.hitl.confirmation import (
    HumanApprovalRecord,
    evaluate_tool_confirmation,
    requires_publish_confirmation,
)
from inkflow.schemas.errors import ErrorCode, build_guided_error, build_validation_error
from inkflow.schemas.models import (
    PublishChannel,
    PublishPostInput,
    PublishPostOutput,
    SocialCampaignInput,
    SocialCampaignOutput,
    SocialPlatform,
)
from inkflow.tools.synthetic_store import get_synthetic_store


def publish_blog_post_to_cms(
    draft_id: str,
    channel: str,
    publish_notes: str = "Standard editorial release",
    tool_context: ToolContext | None = None,
) -> dict[str, Any]:
    """Publish a quality-verified blog draft to the synthetic InkFlow CMS.

    This is a high-stakes external action protected by TWO defense-in-depth gates:
    1. **Quality Self-Eval Gate**: Refuses drafts that have not passed
       ``evaluate_draft_self_score`` (score >= 0.80).
    2. **Human-in-the-Loop (HITL) Confirmation Hook**: Public channels
       (``production_blog``, ``newsletter_feature``) pause execution via both ADK
       ``FunctionTool(require_confirmation=requires_publish_confirmation)`` AND runtime
       ``tool_context.request_confirmation(...)`` until a human explicitly approves.

    Args:
        draft_id: Saved and verified draft identifier matching ``DRF-XXXXXX``.
        channel: Target CMS channel. One of ``"staging"``, ``"internal_preview"``,
            ``"production_blog"``, or ``"newsletter_feature"``.
        publish_notes: Short release note stored in the CMS audit ledger (5-300 chars).
        tool_context: ADK runtime ``ToolContext`` injected automatically for HITL
            confirmation state inspection and resumption.

    Returns:
        Dictionary conforming to ``PublishPostOutput`` (``status`` of ``"published"``,
        ``"pending_confirmation"``, or ``"cancelled"``), or a guided
        ``ToolErrorResponse`` with actionable recovery steps.
    """
    try:
        validated = PublishPostInput.model_validate(
            {
                "draft_id": draft_id,
                "channel": channel,
                "publish_notes": publish_notes,
            }
        )
    except ValidationError as exc:
        return build_validation_error(
            tool_name="publish_blog_post_to_cms",
            exc=exc,
            valid_options=[c.value for c in PublishChannel],
        )

    store = get_synthetic_store()
    draft = store.get_draft(validated.draft_id)
    if draft is None:
        return build_guided_error(
            error_code=ErrorCode.DRAFT_NOT_FOUND,
            message=f"Draft '{validated.draft_id}' was not found; cannot publish to CMS.",
            recovery_instructions=(
                "Verify the draft_id from 'save_blog_draft_revision' or choose an active "
                "draft_id from valid_options before invoking 'publish_blog_post_to_cms'."
            ),
            retryable=True,
            suggested_next_tool="save_blog_draft_revision",
            valid_options=sorted(store.drafts.keys()),
        )

    settings = get_settings()
    if not draft.self_eval_passed or draft.self_eval_score < settings.min_quality_score:
        return build_guided_error(
            error_code=ErrorCode.QUALITY_GATE_NOT_PASSED,
            message=(
                f"Draft '{draft.draft_id}' cannot be published because it has not passed "
                f"the self-evaluation gate (score={draft.self_eval_score:.2f}, "
                f"required>={settings.min_quality_score:.2f})."
            ),
            recovery_instructions=(
                "Run 'validate_blog_draft_quality', 'verify_claim_citations', and "
                "'evaluate_draft_self_score'. Revise until passed == True, then retry."
            ),
            retryable=True,
            suggested_next_tool="evaluate_draft_self_score",
        )

    # Resolve CMS credential via Secret Manager / env (never hardcoded; masked in logs)
    _cms_token = settings.resolve_cms_token()
    _ = _cms_token  # Synthetic demo CMS does not perform outbound network calls

    needs_hitl = requires_publish_confirmation(
        draft_id=draft.draft_id,
        channel=validated.channel.value,
        publish_notes=validated.publish_notes,
    )
    human_confirmed = False

    if needs_hitl:
        decision = evaluate_tool_confirmation(
            tool_context,
            hint=(
                f"Approve publishing '{draft.title}' ({draft.draft_id}, score="
                f"{draft.self_eval_score:.2f}) to PUBLIC channel '{validated.channel.value}'?"
            ),
            payload={
                "action": "publish_blog_post_to_cms",
                "draft_id": draft.draft_id,
                "title": draft.title,
                "slug": draft.slug,
                "channel": validated.channel.value,
                "self_eval_score": draft.self_eval_score,
            },
        )
        if decision == "pending":
            return PublishPostOutput(
                status="pending_confirmation",
                draft_id=draft.draft_id,
                channel=validated.channel,
                human_confirmed=False,
                message=(
                    f"Human confirmation required before publishing '{draft.title}' "
                    f"to '{validated.channel.value}'. Execution paused awaiting approval."
                ),
            ).model_dump(mode="json")

        if decision == "rejected":
            store.record_human_decision(
                HumanApprovalRecord(
                    action="publish_blog_post_to_cms",
                    target_id=draft.draft_id,
                    channel=validated.channel.value,
                    approved=False,
                    reviewer_note="Human reviewer declined public publication.",
                )
            )
            return PublishPostOutput(
                status="cancelled",
                draft_id=draft.draft_id,
                channel=validated.channel,
                human_confirmed=False,
                message=(
                    f"Publication of draft '{draft.draft_id}' to '{validated.channel.value}' "
                    "was cancelled by the human reviewer."
                ),
            ).model_dump(mode="json")

        human_confirmed = True
        store.record_human_decision(
            HumanApprovalRecord(
                action="publish_blog_post_to_cms",
                target_id=draft.draft_id,
                channel=validated.channel.value,
                approved=True,
                reviewer_note=validated.publish_notes,
            )
        )

    pub = store.record_publication(
        draft=draft,
        channel=validated.channel,
        publish_notes=validated.publish_notes,
        human_confirmed=human_confirmed,
    )
    return PublishPostOutput(
        status="published",
        draft_id=draft.draft_id,
        channel=validated.channel,
        publication_id=pub.publication_id,
        live_url=pub.live_url,
        human_confirmed=human_confirmed,
        message=(
            f"Published '{draft.title}' to '{validated.channel.value}' at {pub.live_url}."
        ),
    ).model_dump(mode="json")


def schedule_social_distribution_campaign(
    publication_id: str,
    platforms: list[str],
    announcement_copy: str,
    scheduled_iso_utc: str,
    tool_context: ToolContext | None = None,
) -> dict[str, Any]:
    """Schedule a public social media announcement for an already-published blog post.

    All external social media announcements are irreversible public brand actions and
    UNCONDITIONALLY require explicit Human-in-the-Loop confirmation before scheduling.

    Args:
        publication_id: CMS publication identifier (``PUB-XXXXXX``) returned by
            ``publish_blog_post_to_cms``.
        platforms: Non-empty list of target platforms from ``["linkedin", "x_twitter",
            "dev_community", "hacker_news"]``.
        announcement_copy: Concise announcement copy (20-280 characters, zero PII).
        scheduled_iso_utc: Scheduled UTC ISO-8601 timestamp (``YYYY-MM-DDTHH:MM:SSZ``).
        tool_context: ADK runtime ``ToolContext`` injected automatically for HITL
            confirmation handling.

    Returns:
        Dictionary conforming to ``SocialCampaignOutput`` (``status`` of ``"scheduled"``,
        ``"pending_confirmation"``, or ``"cancelled"``), or a guided
        ``ToolErrorResponse`` on invalid inputs or unknown ``publication_id``.
    """
    try:
        validated = SocialCampaignInput.model_validate(
            {
                "publication_id": publication_id,
                "platforms": platforms,
                "announcement_copy": announcement_copy,
                "scheduled_iso_utc": scheduled_iso_utc,
            }
        )
    except ValidationError as exc:
        return build_validation_error(
            tool_name="schedule_social_distribution_campaign",
            exc=exc,
            valid_options=[p.value for p in SocialPlatform],
        )

    store = get_synthetic_store()
    if validated.publication_id not in store.publications:
        return build_guided_error(
            error_code=ErrorCode.DRAFT_NOT_FOUND,
            message=(
                f"Publication '{validated.publication_id}' was not found; cannot schedule "
                "social distribution."
            ),
            recovery_instructions=(
                "Publish the draft first with 'publish_blog_post_to_cms' and pass its "
                "returned publication_id (PUB-XXXXXX) to 'schedule_social_distribution_campaign'."
            ),
            retryable=True,
            suggested_next_tool="publish_blog_post_to_cms",
            valid_options=sorted(store.publications.keys()),
        )

    settings = get_settings()
    _social_token = settings.resolve_social_token()
    _ = _social_token

    platform_names = [p.value for p in validated.platforms]
    decision = evaluate_tool_confirmation(
        tool_context,
        hint=(
            f"Approve scheduling social campaign for {validated.publication_id} on "
            f"{', '.join(platform_names)} at {validated.scheduled_iso_utc}?"
        ),
        payload={
            "action": "schedule_social_distribution_campaign",
            "publication_id": validated.publication_id,
            "platforms": platform_names,
            "announcement_copy": validated.announcement_copy,
            "scheduled_iso_utc": validated.scheduled_iso_utc,
        },
    )

    if decision == "pending":
        return SocialCampaignOutput(
            status="pending_confirmation",
            publication_id=validated.publication_id,
            platforms=validated.platforms,
            scheduled_iso_utc=validated.scheduled_iso_utc,
            human_confirmed=False,
            message=(
                "Human confirmation required before scheduling external social campaign. "
                "Execution paused awaiting explicit approval."
            ),
        ).model_dump(mode="json")

    if decision == "rejected":
        store.record_human_decision(
            HumanApprovalRecord(
                action="schedule_social_distribution_campaign",
                target_id=validated.publication_id,
                channel=",".join(platform_names),
                approved=False,
                reviewer_note="Human reviewer declined social campaign.",
            )
        )
        return SocialCampaignOutput(
            status="cancelled",
            publication_id=validated.publication_id,
            platforms=validated.platforms,
            scheduled_iso_utc=validated.scheduled_iso_utc,
            human_confirmed=False,
            message="Social distribution campaign was cancelled by the human reviewer.",
        ).model_dump(mode="json")

    store.record_human_decision(
        HumanApprovalRecord(
            action="schedule_social_distribution_campaign",
            target_id=validated.publication_id,
            channel=",".join(platform_names),
            approved=True,
            reviewer_note="Approved for scheduled distribution.",
        )
    )
    campaign = store.record_campaign(
        publication_id=validated.publication_id,
        platforms=validated.platforms,
        announcement_copy=validated.announcement_copy,
        scheduled_iso_utc=validated.scheduled_iso_utc,
        human_confirmed=True,
    )
    return SocialCampaignOutput(
        status="scheduled",
        campaign_id=campaign.campaign_id,
        publication_id=validated.publication_id,
        platforms=validated.platforms,
        scheduled_iso_utc=validated.scheduled_iso_utc,
        human_confirmed=True,
        message=(
            f"Scheduled campaign '{campaign.campaign_id}' across {', '.join(platform_names)} "
            f"for {validated.scheduled_iso_utc}."
        ),
    ).model_dump(mode="json")
