"""Outline, long-form drafting, and bounded iterative critique/revision loop (Pro tier)."""

from __future__ import annotations

from google.adk.agents import LlmAgent, LoopAgent

from inkflow.config.model_router import ModelRouter, TaskComplexity
from inkflow.prompts.constitution import (
    DRAFT_REVISER_INSTRUCTION,
    EDITORIAL_CRITIC_INSTRUCTION,
    OUTLINE_ARCHITECT_INSTRUCTION,
    STATIC_EDITORIAL_CONSTITUTION,
    TECHNICAL_WRITER_INSTRUCTION,
)
from inkflow.schemas.models import ArticleOutline, BlogDraftArtifact
from inkflow.tools.editorial_tools import (
    approve_draft_and_exit_refinement_loop,
    evaluate_draft_self_score,
    save_blog_draft_revision,
    validate_blog_draft_quality,
    verify_claim_citations,
)


def build_outline_architect_agent(router: ModelRouter | None = None) -> LlmAgent:
    """Create the Pro-tier ``outline_architect_agent`` constrained by ``ArticleOutline`` schema.

    Notice this specialist has a strict Pydantic ``output_schema`` and intentionally zero
    tools, adhering to the ADK Generator-Validator separation pattern.
    """
    active_router = router or ModelRouter()
    return LlmAgent(
        name="outline_architect_agent",
        model=active_router.model_for(TaskComplexity.OUTLINE_ARCHITECTURE),
        description=(
            "Designs a structured, SEO-friendly technical article outline strictly conforming "
            "to the ArticleOutline JSON schema."
        ),
        static_instruction=STATIC_EDITORIAL_CONSTITUTION,
        instruction=OUTLINE_ARCHITECT_INSTRUCTION,
        output_schema=ArticleOutline,
        output_key="article_outline",
    )


def build_technical_writer_agent(router: ModelRouter | None = None) -> LlmAgent:
    """Create the Pro-tier ``technical_writer_agent`` constrained by ``BlogDraftArtifact`` schema."""
    active_router = router or ModelRouter()
    return LlmAgent(
        name="technical_writer_agent",
        model=active_router.model_for(TaskComplexity.LONG_FORM_DRAFTING),
        description=(
            "Writes a complete, citation-grounded Markdown blog post strictly conforming to "
            "the BlogDraftArtifact JSON schema."
        ),
        static_instruction=STATIC_EDITORIAL_CONSTITUTION,
        instruction=TECHNICAL_WRITER_INSTRUCTION,
        output_schema=BlogDraftArtifact,
        output_key="current_draft",
    )


def build_editorial_critic_agent(router: ModelRouter | None = None) -> LlmAgent:
    """Create the Pro-tier ``editorial_critic_agent`` running validation, citations, and self-eval."""
    active_router = router or ModelRouter()
    return LlmAgent(
        name="editorial_critic_agent",
        model=active_router.model_for(TaskComplexity.EDITORIAL_CRITIQUE),
        description=(
            "Persists drafts, runs deterministic quality & citation audits, executes the "
            "4-axis Self-Evaluation Guardrail, and escalates to exit refinement when passing."
        ),
        static_instruction=STATIC_EDITORIAL_CONSTITUTION,
        instruction=EDITORIAL_CRITIC_INSTRUCTION,
        tools=[
            save_blog_draft_revision,
            validate_blog_draft_quality,
            verify_claim_citations,
            evaluate_draft_self_score,
            approve_draft_and_exit_refinement_loop,
        ],
        output_key="editorial_critique",
    )


def build_draft_reviser_agent(router: ModelRouter | None = None) -> LlmAgent:
    """Create the Pro-tier ``draft_reviser_agent`` applying line-level critic feedback."""
    active_router = router or ModelRouter()
    return LlmAgent(
        name="draft_reviser_agent",
        model=active_router.model_for(TaskComplexity.TARGETED_REVISION),
        description=(
            "Revises blog drafts to resolve every quality, citation, and brand-voice issue "
            "identified by the editorial critic."
        ),
        static_instruction=STATIC_EDITORIAL_CONSTITUTION,
        instruction=DRAFT_REVISER_INSTRUCTION,
        tools=[save_blog_draft_revision],
        output_key="current_draft",
    )


def build_editorial_refinement_loop(
    router: ModelRouter | None = None,
    *,
    max_iterations: int = 2,
) -> LoopAgent:
    """Create a bounded ADK ``LoopAgent`` pairing critic self-evaluation with revision."""
    active_router = router or ModelRouter()
    return LoopAgent(
        name="editorial_refinement_loop",
        description=(
            "Iteratively audits and refines the technical blog draft until the Self-Evaluation "
            "Guardrail passes or max_iterations is reached."
        ),
        sub_agents=[
            build_editorial_critic_agent(active_router),
            build_draft_reviser_agent(active_router),
        ],
        max_iterations=max_iterations,
    )
