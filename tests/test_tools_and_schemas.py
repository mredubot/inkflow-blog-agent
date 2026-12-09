"""Tests for Category 1: Tool & Interface Design (docstrings, naming, schemas, guided errors)."""

from __future__ import annotations

import inspect

import pytest
from pydantic import ValidationError

from inkflow.schemas.models import (
    SCHEMA_REGISTRY,
    ArticleOutline,
    BlogDraftArtifact,
    TopicSearchInput,
    export_all_json_schemas,
)
from inkflow.tools import (
    approve_draft_and_exit_refinement_loop,
    evaluate_draft_self_score,
    publish_blog_post_to_cms,
    recall_editorial_memory,
    retrieve_brand_style_guidelines,
    save_blog_draft_revision,
    schedule_social_distribution_campaign,
    search_verified_topic_sources,
    validate_blog_draft_quality,
    verify_claim_citations,
)

ALL_TOOLS = [
    search_verified_topic_sources,
    retrieve_brand_style_guidelines,
    recall_editorial_memory,
    save_blog_draft_revision,
    validate_blog_draft_quality,
    verify_claim_citations,
    evaluate_draft_self_score,
    approve_draft_and_exit_refinement_loop,
    publish_blog_post_to_cms,
    schedule_social_distribution_campaign,
]


def test_every_tool_has_comprehensive_docstring_and_descriptive_name() -> None:
    """Every tool must have descriptive verb-noun naming and Args/Returns docs."""
    generic_names = {"search", "update", "save", "publish", "run", "query", "get", "post"}
    for tool_fn in ALL_TOOLS:
        name = tool_fn.__name__
        assert name not in generic_names
        assert "_" in name and len(name.split("_")) >= 3, f"Name too generic: {name}"

        doc = inspect.getdoc(tool_fn)
        assert doc is not None and len(doc) >= 120, f"Docstring too short for {name}"
        assert "Args:" in doc, f"Missing Args section in {name} docstring"
        assert "Returns:" in doc, f"Missing Returns section in {name} docstring"

        sig = inspect.signature(tool_fn)
        for param_name in sig.parameters:
            assert param_name in doc, f"Parameter '{param_name}' undocumented in {name}"


def test_strict_json_schemas_reject_extra_fields_and_export_cleanly() -> None:
    """All tool/agent Pydantic schemas forbid extra fields and export Draft 2020-12 JSON."""
    with pytest.raises(ValidationError):
        TopicSearchInput.model_validate(
            {"topic_query": "agentops", "unexpected_param": "should_fail"}
        )

    with pytest.raises(ValidationError):
        ArticleOutline.model_validate(
            {
                "title": "Valid Technical Article Title",
                "slug": "INVALID SLUG WITH SPACES",
                "audience_profile": "engineering_blog",
                "thesis_statement": "A solid thesis statement exceeding twenty chars.",
                "sections": [
                    {"heading": "Architecture", "key_points": ["Point 1"]},
                    {"heading": "Implementation", "key_points": ["Point 2"]},
                    {"heading": "Takeaways", "key_points": ["Point 3"]},
                ],
                "target_tags": ["adk", "python"],
            }
        )

    exported = export_all_json_schemas()
    assert set(exported.keys()) == set(SCHEMA_REGISTRY.keys())
    for schema_name, schema_doc in exported.items():
        assert schema_doc.get("additionalProperties") is False, f"{schema_name} not strict"


def test_search_verified_topic_sources_success_and_guided_error_recovery() -> None:
    """Verify happy path ranking and structured recovery hints on zero-match or bad inputs."""
    ok = search_verified_topic_sources(
        topic_query="multi-agent orchestration opentelemetry",
        max_results=3,
    )
    assert ok["status"] == "success"
    assert ok["total_matches"] >= 2
    source_ids = {s["source_id"] for s in ok["sources"]}
    assert "SRC-101" in source_ids
    assert "SRC-104" in source_ids

    # Guided error on zero matches
    miss = search_verified_topic_sources(topic_query="quantum underwater basket weaving")
    assert miss["status"] == "error"
    assert miss["error_code"] == "NO_SOURCES_FOUND"
    assert miss["retryable"] is True
    assert miss["suggested_next_tool"] == "search_verified_topic_sources"
    assert len(miss["valid_options"]) > 0
    assert "Broaden topic_query" in miss["recovery_instructions"]

    # Guided error on invalid schema argument
    bad = search_verified_topic_sources(topic_query="a", max_results=999)
    assert bad["status"] == "error"
    assert bad["error_code"] == "INVALID_ARGUMENTS"
    assert "recovery_instructions" in bad


def test_retrieve_brand_style_guidelines_guided_error_on_invalid_profile() -> None:
    """Invalid audience profiles return actionable valid_options instead of crashing."""
    valid = retrieve_brand_style_guidelines("engineering_blog")
    assert valid["status"] == "success"
    assert "architecture" in valid["required_sections"]

    invalid = retrieve_brand_style_guidelines("nonexistent_profile")
    assert invalid["status"] == "error"
    assert invalid["error_code"] == "INVALID_ARGUMENTS"
    assert "engineering_blog" in invalid["valid_options"]


def test_draft_lifecycle_validation_citations_and_pii_scrubbing(
    high_quality_markdown_draft: str,
) -> None:
    """Saving, validating, citation-checking, and self-evaluating a draft succeeds end-to-end."""
    # Inject synthetic PII to verify automatic redaction on save
    draft_with_pii = (
        high_quality_markdown_draft
        + "\nDraft review contact: editorial.test@example.com or 555-234-5678."
    )
    saved = save_blog_draft_revision(
        title="Designing Resilient Multi-Agent Editorial Pipelines",
        slug="resilient-multi-agent-editorial-pipelines",
        meta_description=(
            "Build resilient multi-agent publishing pipelines with ADK, compaction, "
            "OpenTelemetry tracing, and human-in-the-loop publishing controls."
        ),
        tags=["adk", "agentops", "opentelemetry"],
        markdown_body=draft_with_pii,
        audience_profile="engineering_blog",
    )
    assert saved["status"] == "success"
    assert saved["revision_number"] == 1
    assert saved["pii_items_redacted"] >= 2
    draft_id = saved["draft_id"]

    quality = validate_blog_draft_quality(draft_id=draft_id)
    assert quality["status"] == "success"
    assert quality["passed"] is True
    assert quality["issues"] == []

    citations = verify_claim_citations(draft_id=draft_id)
    assert citations["status"] == "success"
    assert citations["all_citations_valid"] is True
    assert "SRC-101" in citations["verified_source_ids"]
    assert citations["unknown_source_ids"] == []

    eval_score = evaluate_draft_self_score(draft_id=draft_id)
    assert eval_score["status"] == "success"
    assert eval_score["passed"] is True
    assert eval_score["overall_score"] >= 0.90

    # Verify unknown draft returns guided DRAFT_NOT_FOUND
    missing = verify_claim_citations(draft_id="DRF-000000")
    assert missing["status"] == "error"
    assert missing["error_code"] == "DRAFT_NOT_FOUND"
    assert missing["suggested_next_tool"] == "save_blog_draft_revision"


def test_blog_draft_artifact_output_schema_validates_clean_payload(
    high_quality_markdown_draft: str,
) -> None:
    """BlogDraftArtifact schema accepts compliant technical drafts."""
    artifact = BlogDraftArtifact(
        title="Designing Resilient Multi-Agent Editorial Pipelines",
        slug="resilient-multi-agent-editorial-pipelines",
        audience_profile="engineering_blog",
        meta_description="Architecture and AgentOps patterns for production ADK blog pipelines.",
        tags=["adk", "agentops"],
        markdown_body=high_quality_markdown_draft,
        cited_source_ids=["SRC-101", "SRC-102", "SRC-104"],
    )
    assert artifact.slug == "resilient-multi-agent-editorial-pipelines"
