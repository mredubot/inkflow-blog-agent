"""Editorial persistence, validation, citation auditing, self-eval, and loop-exit tools."""

from __future__ import annotations

import re
from typing import Any

from google.adk.tools.tool_context import ToolContext
from pydantic import ValidationError

from inkflow.config.settings import get_settings
from inkflow.guardrails.self_eval import SelfEvaluationGuardrail
from inkflow.observability.pii_redactor import get_pii_redactor
from inkflow.schemas.errors import ErrorCode, build_guided_error, build_validation_error
from inkflow.schemas.models import (
    AudienceProfile,
    CitationVerificationInput,
    CitationVerificationOutput,
    DraftValidationInput,
    DraftValidationOutput,
    QualitySelfEvalInput,
    SaveDraftInput,
    SaveDraftOutput,
)
from inkflow.tools.synthetic_store import get_synthetic_store

_CITATION_RE = re.compile(r"\[(SRC-\d{3})\]")
_HEADING_RE = re.compile(r"^#{1,3}\s+\S+", re.MULTILINE)


def save_blog_draft_revision(
    title: str,
    slug: str,
    meta_description: str,
    tags: list[str],
    markdown_body: str,
    audience_profile: str = "engineering_blog",
    draft_id: str | None = None,
) -> dict[str, Any]:
    """Persist a new blog draft or save an incremented revision after scrubbing PII.

    Call this tool before running quality validation, citation verification, or
    self-evaluation. Any detected PII or credentials inside the body or metadata are
    automatically redacted prior to persistence.

    Args:
        title: Headline for the blog post (10-120 characters).
        slug: URL-safe lowercase kebab-case slug (e.g., ``"agentops-tracing-guide"``).
        meta_description: SEO summary between 20 and 160 characters.
        tags: List of 1-8 lowercase topic tags (e.g., ``["adk", "agentops", "python"]``).
        markdown_body: Full Markdown article text (minimum 100 characters) including
            inline ``[SRC-XXX]`` citations.
        audience_profile: Audience profile (``"engineering_blog"``,
            ``"executive_briefing"``, or ``"developer_tutorial"``).
        draft_id: Optional existing draft ID (``DRF-XXXXXX``) when saving a revised
            version of an existing article; omit to create a new draft ID.

    Returns:
        Dictionary conforming to ``SaveDraftOutput`` containing ``draft_id``,
        ``revision_number``, ``word_count``, and ``pii_items_redacted``, or a guided
        ``ToolErrorResponse`` if any schema constraint is violated.
    """
    try:
        validated = SaveDraftInput.model_validate(
            {
                "title": title,
                "slug": slug,
                "audience_profile": audience_profile,
                "meta_description": meta_description,
                "tags": tags,
                "markdown_body": markdown_body,
                "draft_id": draft_id,
            }
        )
    except ValidationError as exc:
        return build_validation_error(
            tool_name="save_blog_draft_revision",
            exc=exc,
            valid_options=[p.value for p in AudienceProfile],
        )

    redactor = get_pii_redactor()
    body_redaction = redactor.redact_text(validated.markdown_body)
    meta_redaction = redactor.redact_text(validated.meta_description)
    total_redacted = body_redaction.redaction_count + meta_redaction.redaction_count

    store = get_synthetic_store()
    record = store.save_draft(
        title=validated.title,
        slug=validated.slug,
        audience_profile=validated.audience_profile,
        meta_description=meta_redaction.redacted_text,
        tags=[t.strip().lower() for t in validated.tags],
        markdown_body=body_redaction.redacted_text,
        draft_id=validated.draft_id,
    )

    output = SaveDraftOutput(
        draft_id=record.draft_id,
        revision_number=record.revision_number,
        word_count=len(record.markdown_body.split()),
        pii_items_redacted=total_redacted,
        saved_at=record.saved_at,
    )
    return output.model_dump(mode="json")


def validate_blog_draft_quality(
    draft_id: str,
    audience_profile: str = "engineering_blog",
) -> dict[str, Any]:
    """Deterministically audit a saved draft against editorial structure and brand rules.

    Checks word-count bounds, Markdown heading depth, presence of code snippets or
    actionable checklists, required audience sections, SEO meta description length,
    and absence of banned marketing buzzwords.

    Args:
        draft_id: Saved draft identifier matching ``DRF-XXXXXX`` returned by
            ``save_blog_draft_revision``.
        audience_profile: Audience profile to validate against (``"engineering_blog"``,
            ``"executive_briefing"``, or ``"developer_tutorial"``).

    Returns:
        Dictionary conforming to ``DraftValidationOutput`` with ``passed``, ``issues``,
        and ``warnings``, or a guided ``ToolErrorResponse`` if the draft does not exist.
    """
    try:
        validated = DraftValidationInput.model_validate(
            {"draft_id": draft_id, "audience_profile": audience_profile}
        )
    except ValidationError as exc:
        return build_validation_error(
            tool_name="validate_blog_draft_quality",
            exc=exc,
            valid_options=[p.value for p in AudienceProfile],
        )

    store = get_synthetic_store()
    draft = store.get_draft(validated.draft_id)
    if draft is None:
        return build_guided_error(
            error_code=ErrorCode.DRAFT_NOT_FOUND,
            message=f"Draft '{validated.draft_id}' was not found in the editorial repository.",
            recovery_instructions=(
                "Persist the draft first using 'save_blog_draft_revision' or choose an "
                "existing draft_id from valid_options, then retry 'validate_blog_draft_quality'."
            ),
            retryable=True,
            suggested_next_tool="save_blog_draft_revision",
            valid_options=sorted(store.drafts.keys()),
        )

    guidelines = store.brand_profiles[validated.audience_profile]
    body = draft.markdown_body
    lower_body = body.lower()
    word_count = len(body.split())
    headings = _HEADING_RE.findall(body)
    has_code_or_checklist = ("```" in body) or ("- " in body)
    banned_found = [w for w in guidelines["banned_buzzwords"] if w.lower() in lower_body]
    missing_sections = [
        sec for sec in guidelines["required_sections"] if sec.lower() not in lower_body
    ]

    issues: list[str] = []
    warnings: list[str] = []

    if word_count < guidelines["min_word_count"]:
        issues.append(
            f"Word count ({word_count}) is below minimum ({guidelines['min_word_count']})."
        )
    if word_count > guidelines["max_word_count"]:
        warnings.append(
            f"Word count ({word_count}) exceeds target ceiling ({guidelines['max_word_count']})."
        )
    if len(headings) < 3:
        issues.append(f"Found {len(headings)} Markdown headings; include at least 3.")
    if not has_code_or_checklist:
        issues.append("Include at least one fenced code block or bulleted checklist.")
    if banned_found:
        issues.append(f"Banned buzzwords detected: {', '.join(banned_found)}.")
    if missing_sections:
        issues.append(f"Missing required sections: {', '.join(missing_sections)}.")
    if len(draft.meta_description) > guidelines["max_meta_description_chars"]:
        issues.append(
            f"Meta description length ({len(draft.meta_description)}) exceeds "
            f"{guidelines['max_meta_description_chars']} chars."
        )

    passed = len(issues) == 0
    draft.quality_validated = passed

    output = DraftValidationOutput(
        draft_id=draft.draft_id,
        passed=passed,
        word_count=word_count,
        heading_count=len(headings),
        has_code_or_checklist=has_code_or_checklist,
        banned_buzzwords_found=banned_found,
        missing_required_sections=missing_sections,
        warnings=warnings,
        issues=issues,
    )
    return output.model_dump(mode="json")


def verify_claim_citations(draft_id: str) -> dict[str, Any]:
    """Audit all ``[SRC-XXX]`` citations inside a saved draft against the verified catalog.

    Ensures zero fabricated or hallucinated citations exist before the draft can pass
    the self-evaluation guardrail or be submitted for human publishing approval.

    Args:
        draft_id: Saved draft identifier matching ``DRF-XXXXXX``.

    Returns:
        Dictionary conforming to ``CitationVerificationOutput`` reporting
        ``all_citations_valid``, ``verified_source_ids``, and ``unknown_source_ids``,
        or a guided ``ToolErrorResponse`` if the draft cannot be found.
    """
    try:
        validated = CitationVerificationInput.model_validate({"draft_id": draft_id})
    except ValidationError as exc:
        return build_validation_error(
            tool_name="verify_claim_citations",
            exc=exc,
        )

    store = get_synthetic_store()
    draft = store.get_draft(validated.draft_id)
    if draft is None:
        return build_guided_error(
            error_code=ErrorCode.DRAFT_NOT_FOUND,
            message=f"Draft '{validated.draft_id}' was not found for citation verification.",
            recovery_instructions=(
                "Save the draft using 'save_blog_draft_revision' and pass the returned "
                "draft_id to 'verify_claim_citations'."
            ),
            retryable=True,
            suggested_next_tool="save_blog_draft_revision",
            valid_options=sorted(store.drafts.keys()),
        )

    cited = _CITATION_RE.findall(draft.markdown_body)
    unique_cited = sorted(set(cited))
    catalog_ids = set(store.sources.keys())

    verified_ids = [sid for sid in unique_cited if sid in catalog_ids]
    unknown_ids = [sid for sid in unique_cited if sid not in catalog_ids]
    all_valid = len(verified_ids) > 0 and len(unknown_ids) == 0
    draft.citations_verified = all_valid

    if not cited:
        recommendation = (
            "No [SRC-XXX] citations found. Call 'search_verified_topic_sources' and "
            "cite at least two verified sources inline."
        )
    elif unknown_ids:
        recommendation = (
            f"Replace unverified citation IDs ({', '.join(unknown_ids)}) with verified "
            f"IDs from the catalog: {', '.join(sorted(catalog_ids))}."
        )
    else:
        recommendation = "All citations map cleanly to verified knowledge-base entries."

    output = CitationVerificationOutput(
        draft_id=draft.draft_id,
        all_citations_valid=all_valid,
        verified_source_ids=verified_ids,
        unknown_source_ids=unknown_ids,
        citation_count=len(cited),
        recommendation=recommendation,
    )
    return output.model_dump(mode="json")


def evaluate_draft_self_score(
    draft_id: str,
    audience_profile: str = "engineering_blog",
) -> dict[str, Any]:
    """Run the 4-axis Self-Evaluation Guardrail to gate publishing eligibility.

    Computes factual grounding, brand voice, structural clarity, and safety/PII scores
    against the configured editorial pass threshold (default ``0.80``). Persists the
    resulting score on the draft record so ``SecurityPolicyPlugin`` can verify gate
    compliance prior to CMS publication.

    Args:
        draft_id: Saved draft identifier matching ``DRF-XXXXXX``.
        audience_profile: Target editorial audience profile used to score voice and length.

    Returns:
        Dictionary conforming to ``QualitySelfEvalScore`` including ``overall_score``,
        ``passed``, and ``actionable_feedback``, or a guided ``ToolErrorResponse``.
    """
    try:
        validated = QualitySelfEvalInput.model_validate(
            {"draft_id": draft_id, "audience_profile": audience_profile}
        )
    except ValidationError as exc:
        return build_validation_error(
            tool_name="evaluate_draft_self_score",
            exc=exc,
            valid_options=[p.value for p in AudienceProfile],
        )

    store = get_synthetic_store()
    draft = store.get_draft(validated.draft_id)
    if draft is None:
        return build_guided_error(
            error_code=ErrorCode.DRAFT_NOT_FOUND,
            message=f"Draft '{validated.draft_id}' was not found for self-evaluation.",
            recovery_instructions=(
                "Call 'save_blog_draft_revision' first, then run 'evaluate_draft_self_score' "
                "using the returned draft_id."
            ),
            retryable=True,
            suggested_next_tool="save_blog_draft_revision",
            valid_options=sorted(store.drafts.keys()),
        )

    guidelines = store.brand_profiles[validated.audience_profile]
    settings = get_settings()
    guardrail = SelfEvaluationGuardrail(threshold=settings.min_quality_score)

    score = guardrail.evaluate(
        draft_id=draft.draft_id,
        markdown_body=draft.markdown_body,
        meta_description=draft.meta_description,
        audience_profile=validated.audience_profile,
        verified_source_catalog=set(store.sources.keys()),
        banned_buzzwords=list(guidelines["banned_buzzwords"]),
        min_word_count=int(guidelines["min_word_count"]),
        max_word_count=int(guidelines["max_word_count"]),
        required_sections=list(guidelines["required_sections"]),
    )

    draft.self_eval_passed = score.passed
    draft.self_eval_score = score.overall_score
    return score.model_dump(mode="json")


def approve_draft_and_exit_refinement_loop(
    draft_id: str,
    rationale: str,
    tool_context: ToolContext | None = None,
) -> dict[str, Any]:
    """Signal ADK ``LoopAgent`` escalation to exit refinement once a draft passes self-eval.

    Invoke this tool ONLY after ``evaluate_draft_self_score`` returns ``passed=True``
    and ``verify_claim_citations`` confirms zero unverified citations. Setting
    ``tool_context.actions.escalate = True`` terminates the refinement loop cleanly so
    the SequentialAgent proceeds directly to the publishing stage.

    Args:
        draft_id: Verified draft identifier (``DRF-XXXXXX``) ready for publication.
        rationale: Brief summary explaining why the draft passed editorial standards.
        tool_context: ADK runtime ``ToolContext`` injected automatically to trigger
            ``tool_context.actions.escalate = True``.

    Returns:
        Dictionary confirming loop exit status, or a guided ``ToolErrorResponse`` if
        the draft has not yet passed self-evaluation.
    """
    store = get_synthetic_store()
    draft = store.get_draft(draft_id)
    if draft is None:
        return build_guided_error(
            error_code=ErrorCode.DRAFT_NOT_FOUND,
            message=f"Cannot exit refinement loop: draft '{draft_id}' does not exist.",
            recovery_instructions=(
                "Save and evaluate the draft before calling approve_draft_and_exit_refinement_loop."
            ),
            retryable=True,
            suggested_next_tool="save_blog_draft_revision",
            valid_options=sorted(store.drafts.keys()),
        )

    if not draft.self_eval_passed:
        return build_guided_error(
            error_code=ErrorCode.QUALITY_GATE_NOT_PASSED,
            message=(
                f"Draft '{draft_id}' has not passed self-evaluation "
                f"(score={draft.self_eval_score:.2f}); refinement loop cannot exit yet."
            ),
            recovery_instructions=(
                "Revise the draft to address every item in actionable_feedback, call "
                "'save_blog_draft_revision', and re-run 'evaluate_draft_self_score'."
            ),
            retryable=True,
            suggested_next_tool="evaluate_draft_self_score",
        )

    if tool_context is not None:
        actions = getattr(tool_context, "actions", None)
        if actions is not None:
            actions.escalate = True

    return {
        "status": "approved_for_publishing",
        "draft_id": draft_id,
        "self_eval_score": draft.self_eval_score,
        "rationale": rationale,
        "loop_exited": True,
    }
