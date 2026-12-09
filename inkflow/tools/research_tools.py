"""Research and brand-guideline retrieval tools with strict JSON schema validation."""

from __future__ import annotations

import re
from typing import Any

from pydantic import ValidationError

from inkflow.schemas.errors import ErrorCode, build_guided_error, build_validation_error
from inkflow.schemas.models import (
    AudienceProfile,
    BrandStyleInput,
    BrandStyleOutput,
    TopicSearchInput,
    TopicSearchOutput,
    VerifiedSource,
)
from inkflow.tools.synthetic_store import get_synthetic_store

_WORD_RE = re.compile(r"[a-z0-9]{2,}")


def search_verified_topic_sources(
    topic_query: str,
    max_results: int = 4,
    min_year: int = 2024,
) -> dict[str, Any]:
    """Search the curated editorial knowledge base for verified technical sources.

    Invoke this tool during the research stage to ground every technical claim,
    architecture recommendation, and benchmark in verified ``[SRC-XXX]`` citations.
    Never invent statistics or external URLs without calling this tool first.

    Args:
        topic_query: Concise technical topic or keywords (3-200 characters), e.g.
            ``"multi-agent orchestration opentelemetry"`` or ``"context compaction"``.
        max_results: Maximum number of ranked sources to return (integer 1-10,
            defaults to 4).
        min_year: Minimum publication year for freshness filtering (integer 2020-2030,
            defaults to 2024).

    Returns:
        Dictionary conforming to ``TopicSearchOutput`` on success (``status="success"``,
        ``total_matches``, and ranked ``sources`` with ``source_id`` and ``key_facts``),
        or a guided ``ToolErrorResponse`` (``status="error"``) with recovery hints if
        arguments fail schema validation or zero matching sources exist.
    """
    try:
        validated = TopicSearchInput.model_validate(
            {
                "topic_query": topic_query,
                "max_results": max_results,
                "min_year": min_year,
            }
        )
    except ValidationError as exc:
        return build_validation_error(
            tool_name="search_verified_topic_sources",
            exc=exc,
            valid_options=[
                "multi-agent orchestration",
                "strategic model routing",
                "context compaction and memory",
                "opentelemetry observability",
                "human-in-the-loop guardrails",
                "automated evals and terraform cicd",
            ],
        )

    store = get_synthetic_store()
    query_tokens = set(_WORD_RE.findall(validated.topic_query.lower()))
    ranked: list[VerifiedSource] = []

    for src in store.sources.values():
        if src["published_year"] < validated.min_year:
            continue
        haystack = " ".join(
            [src["title"], " ".join(src["tags"]), " ".join(src["key_facts"])]
        ).lower()
        haystack_tokens = set(_WORD_RE.findall(haystack))
        overlap = query_tokens & haystack_tokens
        if not overlap:
            continue
        score = round(min(1.0, len(overlap) / max(1, len(query_tokens))), 4)
        ranked.append(
            VerifiedSource(
                source_id=src["source_id"],
                title=src["title"],
                publisher=src["publisher"],
                published_year=src["published_year"],
                canonical_url=src["canonical_url"],
                tags=list(src["tags"]),
                key_facts=list(src["key_facts"]),
                relevance_score=score,
            )
        )

    ranked.sort(key=lambda item: (item.relevance_score, item.published_year), reverse=True)
    top_matches = ranked[: validated.max_results]

    if not top_matches:
        available_tags = sorted(
            {tag for src in store.sources.values() for tag in src["tags"]}
        )
        return build_guided_error(
            error_code=ErrorCode.NO_SOURCES_FOUND,
            message=(
                f"No verified sources matched topic_query='{validated.topic_query}' "
                f"with min_year >= {validated.min_year}."
            ),
            recovery_instructions=(
                "Broaden topic_query using one or more supported domain keywords listed "
                "in valid_options, or lower min_year to 2024, then re-invoke "
                "search_verified_topic_sources."
            ),
            retryable=True,
            suggested_next_tool="search_verified_topic_sources",
            valid_options=available_tags[:12],
        )

    output = TopicSearchOutput(
        query=validated.topic_query,
        total_matches=len(top_matches),
        sources=top_matches,
    )
    return output.model_dump(mode="json")


def retrieve_brand_style_guidelines(
    audience_profile: str = "engineering_blog",
) -> dict[str, Any]:
    """Retrieve official editorial voice, length, section, and buzzword rules for an audience.

    Call this tool before outlining or drafting any article so the outline architect
    and technical writer enforce the exact word-count targets, required headings,
    citation format, and banned marketing terms for the requested audience.

    Args:
        audience_profile: Target audience profile identifier. Must be one of:
            ``"engineering_blog"``, ``"executive_briefing"``, or
            ``"developer_tutorial"``. Defaults to ``"engineering_blog"``.

    Returns:
        Dictionary conforming to ``BrandStyleOutput`` on success, or a guided
        ``ToolErrorResponse`` listing all valid ``audience_profile`` options if an
        unsupported profile name is supplied.
    """
    try:
        validated = BrandStyleInput.model_validate({"audience_profile": audience_profile})
    except ValidationError as exc:
        return build_validation_error(
            tool_name="retrieve_brand_style_guidelines",
            exc=exc,
            valid_options=[p.value for p in AudienceProfile],
        )

    store = get_synthetic_store()
    profile_data = store.brand_profiles[validated.audience_profile]
    output = BrandStyleOutput(
        audience_profile=validated.audience_profile,
        voice_and_tone=profile_data["voice_and_tone"],
        min_word_count=profile_data["min_word_count"],
        max_word_count=profile_data["max_word_count"],
        required_sections=list(profile_data["required_sections"]),
        banned_buzzwords=list(profile_data["banned_buzzwords"]),
        citation_format=profile_data["citation_format"],
        max_meta_description_chars=profile_data["max_meta_description_chars"],
    )
    return output.model_dump(mode="json")
