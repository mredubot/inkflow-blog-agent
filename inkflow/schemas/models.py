"""Strict Pydantic v2 JSON schemas for all InkFlow tools and structured agent handoffs."""

from __future__ import annotations

import re
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

_SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
_DRAFT_ID_RE = re.compile(r"^DRF-[A-Z0-9]{6,12}$")


class AudienceProfile(str, Enum):
    """Supported synthetic editorial audience profiles."""

    ENGINEERING_BLOG = "engineering_blog"
    EXECUTIVE_BRIEFING = "executive_briefing"
    DEVELOPER_TUTORIAL = "developer_tutorial"


class PublishChannel(str, Enum):
    """Supported CMS publishing channels."""

    STAGING = "staging"
    INTERNAL_PREVIEW = "internal_preview"
    PRODUCTION_BLOG = "production_blog"
    NEWSLETTER_FEATURE = "newsletter_feature"


class SocialPlatform(str, Enum):
    """Supported synthetic external social distribution platforms."""

    LINKEDIN = "linkedin"
    X_TWITTER = "x_twitter"
    DEV_COMMUNITY = "dev_community"
    HACKER_NEWS = "hacker_news"


# ---------------------------------------------------------------------------
# Tool 1: search_verified_topic_sources
# ---------------------------------------------------------------------------


class TopicSearchInput(BaseModel):
    """Validated input schema for ``search_verified_topic_sources``."""

    model_config = ConfigDict(extra="forbid")

    topic_query: str = Field(
        ...,
        min_length=3,
        max_length=200,
        description="Focused technical topic or keywords to search in the curated knowledge base.",
    )
    max_results: int = Field(
        default=4,
        ge=1,
        le=10,
        description="Maximum number of verified sources to return (1-10).",
    )
    min_year: int = Field(
        default=2024,
        ge=2020,
        le=2030,
        description="Earliest publication year acceptable for freshness filtering.",
    )


class VerifiedSource(BaseModel):
    """Single curated, synthetic technical source entry."""

    model_config = ConfigDict(extra="forbid")

    source_id: str = Field(..., pattern=r"^SRC-\d{3}$")
    title: str
    publisher: str
    published_year: int
    canonical_url: str
    tags: list[str]
    key_facts: list[str]
    relevance_score: float = Field(..., ge=0.0, le=1.0)


class TopicSearchOutput(BaseModel):
    """Validated output schema for ``search_verified_topic_sources``."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["success"] = "success"
    query: str
    total_matches: int = Field(..., ge=0)
    sources: list[VerifiedSource]


# ---------------------------------------------------------------------------
# Tool 2: retrieve_brand_style_guidelines
# ---------------------------------------------------------------------------


class BrandStyleInput(BaseModel):
    """Validated input schema for ``retrieve_brand_style_guidelines``."""

    model_config = ConfigDict(extra="forbid")

    audience_profile: AudienceProfile = Field(
        default=AudienceProfile.ENGINEERING_BLOG,
        description="Target editorial audience profile.",
    )


class BrandStyleOutput(BaseModel):
    """Validated output schema for ``retrieve_brand_style_guidelines``."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["success"] = "success"
    audience_profile: AudienceProfile
    voice_and_tone: str
    min_word_count: int = Field(..., ge=100)
    max_word_count: int = Field(..., le=5000)
    required_sections: list[str]
    banned_buzzwords: list[str]
    citation_format: str
    max_meta_description_chars: int = Field(default=160, ge=50, le=200)


# ---------------------------------------------------------------------------
# Tool 3: recall_editorial_memory
# ---------------------------------------------------------------------------


class EditorialMemoryQueryInput(BaseModel):
    """Validated input schema for ``recall_editorial_memory``."""

    model_config = ConfigDict(extra="forbid")

    query: str = Field(
        ...,
        min_length=2,
        max_length=200,
        description="Natural-language query for recalling prior author preferences or editorial rules.",
    )
    user_id: str = Field(
        default="default_author",
        min_length=1,
        max_length=64,
        description="Logical author identifier scoping memory retrieval.",
    )
    top_k: int = Field(
        default=5,
        ge=1,
        le=15,
        description="Maximum number of relevant editorial memories to return.",
    )


class EditorialMemoryEntry(BaseModel):
    """Single recalled editorial memory snippet (PII-scrubbed)."""

    model_config = ConfigDict(extra="forbid")

    memory_id: str
    summary: str
    category: str
    similarity_score: float = Field(..., ge=0.0, le=1.0)
    recorded_at: str


class EditorialMemoryOutput(BaseModel):
    """Validated output schema for ``recall_editorial_memory``."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["success"] = "success"
    user_id: str
    query: str
    memories: list[EditorialMemoryEntry]


# ---------------------------------------------------------------------------
# Structured LLM Handoff Schemas (ADK output_schema on specialist agents)
# ---------------------------------------------------------------------------


class OutlineSection(BaseModel):
    """Single section inside a structured ``ArticleOutline``."""

    model_config = ConfigDict(extra="forbid")

    heading: str = Field(..., min_length=3, max_length=120)
    key_points: list[str] = Field(..., min_length=1, max_length=6)
    cited_source_ids: list[str] = Field(
        default_factory=list,
        description="Verified source IDs (e.g. SRC-101) backing claims in this section.",
    )


class ArticleOutline(BaseModel):
    """Strict ``output_schema`` enforced on ``outline_architect_agent``."""

    model_config = ConfigDict(extra="forbid")

    title: str = Field(..., min_length=10, max_length=120)
    slug: str = Field(..., min_length=3, max_length=80)
    audience_profile: AudienceProfile
    thesis_statement: str = Field(..., min_length=20, max_length=400)
    sections: list[OutlineSection] = Field(..., min_length=3, max_length=6)
    target_tags: list[str] = Field(..., min_length=2, max_length=6)

    @field_validator("slug")
    @classmethod
    def _validate_slug(cls, value: str) -> str:
        if not _SLUG_RE.match(value):
            raise ValueError("slug must be lowercase kebab-case (e.g., 'multi-agent-patterns')")
        return value


class BlogDraftArtifact(BaseModel):
    """Strict ``output_schema`` enforced on ``technical_writer_agent``."""

    model_config = ConfigDict(extra="forbid")

    title: str = Field(..., min_length=10, max_length=120)
    slug: str = Field(..., min_length=3, max_length=80)
    audience_profile: AudienceProfile
    meta_description: str = Field(..., min_length=30, max_length=160)
    tags: list[str] = Field(..., min_length=2, max_length=6)
    markdown_body: str = Field(..., min_length=200)
    cited_source_ids: list[str] = Field(
        ...,
        min_length=1,
        description="All verified [SRC-XXX] IDs cited inside markdown_body.",
    )

    @field_validator("slug")
    @classmethod
    def _validate_slug(cls, value: str) -> str:
        if not _SLUG_RE.match(value):
            raise ValueError("slug must be lowercase kebab-case (e.g., 'agentops-in-production')")
        return value


# ---------------------------------------------------------------------------
# Tool 4: save_blog_draft_revision
# ---------------------------------------------------------------------------


class SaveDraftInput(BaseModel):
    """Validated input schema for ``save_blog_draft_revision``."""

    model_config = ConfigDict(extra="forbid")

    title: str = Field(..., min_length=10, max_length=120)
    slug: str = Field(..., min_length=3, max_length=80)
    audience_profile: AudienceProfile = AudienceProfile.ENGINEERING_BLOG
    meta_description: str = Field(..., min_length=20, max_length=160)
    tags: list[str] = Field(..., min_length=1, max_length=8)
    markdown_body: str = Field(..., min_length=100)
    draft_id: str | None = Field(
        default=None,
        description="Existing draft ID (DRF-XXXXXX) to create a new revision, or omit to create.",
    )

    @field_validator("slug")
    @classmethod
    def _validate_slug(cls, value: str) -> str:
        if not _SLUG_RE.match(value):
            raise ValueError("slug must be lowercase kebab-case using only [a-z0-9-]")
        return value

    @field_validator("draft_id")
    @classmethod
    def _validate_draft_id(cls, value: str | None) -> str | None:
        if value is not None and not _DRAFT_ID_RE.match(value):
            raise ValueError("draft_id must match format DRF-XXXXXX (6-12 uppercase alphanumerics)")
        return value


class SaveDraftOutput(BaseModel):
    """Validated output schema for ``save_blog_draft_revision``."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["success"] = "success"
    draft_id: str
    revision_number: int = Field(..., ge=1)
    word_count: int = Field(..., ge=0)
    pii_items_redacted: int = Field(..., ge=0)
    saved_at: str


# ---------------------------------------------------------------------------
# Tool 5: validate_blog_draft_quality
# ---------------------------------------------------------------------------


class DraftValidationInput(BaseModel):
    """Validated input schema for ``validate_blog_draft_quality``."""

    model_config = ConfigDict(extra="forbid")

    draft_id: str = Field(..., pattern=r"^DRF-[A-Z0-9]{6,12}$")
    audience_profile: AudienceProfile = AudienceProfile.ENGINEERING_BLOG


class DraftValidationOutput(BaseModel):
    """Validated output schema for ``validate_blog_draft_quality``."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["success"] = "success"
    draft_id: str
    passed: bool
    word_count: int
    heading_count: int
    has_code_or_checklist: bool
    banned_buzzwords_found: list[str]
    missing_required_sections: list[str]
    warnings: list[str]
    issues: list[str]


# ---------------------------------------------------------------------------
# Tool 6: verify_claim_citations
# ---------------------------------------------------------------------------


class CitationVerificationInput(BaseModel):
    """Validated input schema for ``verify_claim_citations``."""

    model_config = ConfigDict(extra="forbid")

    draft_id: str = Field(..., pattern=r"^DRF-[A-Z0-9]{6,12}$")


class CitationVerificationOutput(BaseModel):
    """Validated output schema for ``verify_claim_citations``."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["success"] = "success"
    draft_id: str
    all_citations_valid: bool
    verified_source_ids: list[str]
    unknown_source_ids: list[str]
    citation_count: int = Field(..., ge=0)
    recommendation: str


# ---------------------------------------------------------------------------
# Tool 7: evaluate_draft_self_score (Self-Evaluation Guardrail)
# ---------------------------------------------------------------------------


class QualitySelfEvalInput(BaseModel):
    """Validated input schema for ``evaluate_draft_self_score``."""

    model_config = ConfigDict(extra="forbid")

    draft_id: str = Field(..., pattern=r"^DRF-[A-Z0-9]{6,12}$")
    audience_profile: AudienceProfile = AudienceProfile.ENGINEERING_BLOG


class QualitySelfEvalScore(BaseModel):
    """Multi-axis self-evaluation scorecard required to unlock publication."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["success"] = "success"
    draft_id: str
    factual_grounding_score: float = Field(..., ge=0.0, le=1.0)
    brand_voice_score: float = Field(..., ge=0.0, le=1.0)
    structural_clarity_score: float = Field(..., ge=0.0, le=1.0)
    safety_and_pii_score: float = Field(..., ge=0.0, le=1.0)
    overall_score: float = Field(..., ge=0.0, le=1.0)
    threshold: float = Field(..., ge=0.0, le=1.0)
    passed: bool
    actionable_feedback: list[str]


# ---------------------------------------------------------------------------
# Tool 8 & 9: High-Stakes HITL Publishing Tools
# ---------------------------------------------------------------------------


class PublishPostInput(BaseModel):
    """Validated input schema for ``publish_blog_post_to_cms``."""

    model_config = ConfigDict(extra="forbid")

    draft_id: str = Field(..., pattern=r"^DRF-[A-Z0-9]{6,12}$")
    channel: PublishChannel = Field(
        ...,
        description="Target CMS publication channel (public channels enforce HITL confirmation).",
    )
    publish_notes: str = Field(
        default="Standard editorial release",
        min_length=5,
        max_length=300,
        description="Short release note recorded in the CMS audit log.",
    )


class PublishPostOutput(BaseModel):
    """Validated output schema for ``publish_blog_post_to_cms``."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["published", "pending_confirmation", "cancelled"]
    draft_id: str
    channel: PublishChannel
    publication_id: str | None = None
    live_url: str | None = None
    human_confirmed: bool = False
    message: str


class SocialCampaignInput(BaseModel):
    """Validated input schema for ``schedule_social_distribution_campaign``."""

    model_config = ConfigDict(extra="forbid")

    publication_id: str = Field(..., pattern=r"^PUB-[A-Z0-9]{6,12}$")
    platforms: list[SocialPlatform] = Field(..., min_length=1, max_length=4)
    announcement_copy: str = Field(..., min_length=20, max_length=280)
    scheduled_iso_utc: str = Field(
        ...,
        pattern=r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$",
        description="UTC ISO-8601 timestamp (YYYY-MM-DDTHH:MM:SSZ).",
    )


class SocialCampaignOutput(BaseModel):
    """Validated output schema for ``schedule_social_distribution_campaign``."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["scheduled", "pending_confirmation", "cancelled"]
    campaign_id: str | None = None
    publication_id: str
    platforms: list[SocialPlatform]
    scheduled_iso_utc: str
    human_confirmed: bool = False
    message: str


SCHEMA_REGISTRY: dict[str, type[BaseModel]] = {
    "topic_search_input": TopicSearchInput,
    "topic_search_output": TopicSearchOutput,
    "brand_style_input": BrandStyleInput,
    "brand_style_output": BrandStyleOutput,
    "editorial_memory_query_input": EditorialMemoryQueryInput,
    "editorial_memory_output": EditorialMemoryOutput,
    "article_outline": ArticleOutline,
    "blog_draft_artifact": BlogDraftArtifact,
    "save_draft_input": SaveDraftInput,
    "save_draft_output": SaveDraftOutput,
    "draft_validation_input": DraftValidationInput,
    "draft_validation_output": DraftValidationOutput,
    "citation_verification_input": CitationVerificationInput,
    "citation_verification_output": CitationVerificationOutput,
    "quality_self_eval_input": QualitySelfEvalInput,
    "quality_self_eval_score": QualitySelfEvalScore,
    "publish_post_input": PublishPostInput,
    "publish_post_output": PublishPostOutput,
    "social_campaign_input": SocialCampaignInput,
    "social_campaign_output": SocialCampaignOutput,
}


def export_all_json_schemas() -> dict[str, dict[str, Any]]:
    """Export JSON Schema (Draft 2020-12) definitions for every tool and agent contract."""
    return {name: model.model_json_schema() for name, model in SCHEMA_REGISTRY.items()}
