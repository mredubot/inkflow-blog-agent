"""Root Coordinator and end-to-end Sequential blog production pipeline."""

from __future__ import annotations

from google.adk.agents import LlmAgent, SequentialAgent

from inkflow.agents.drafting_stage import (
    build_editorial_refinement_loop,
    build_outline_architect_agent,
    build_technical_writer_agent,
)
from inkflow.agents.publishing_stage import build_publishing_specialist_agent
from inkflow.agents.research_stage import (
    build_brand_strategist_agent,
    build_parallel_research_stage,
)
from inkflow.config.model_router import ModelRouter, TaskComplexity
from inkflow.prompts.constitution import (
    COORDINATOR_INSTRUCTION,
    STATIC_EDITORIAL_CONSTITUTION,
)
from inkflow.tools.memory_tools import recall_editorial_memory


def build_blog_production_pipeline(router: ModelRouter | None = None) -> SequentialAgent:
    """Compose the 5-stage deterministic ``SequentialAgent`` editorial pipeline.

    Stage order:
        1. ``research_and_guidelines_stage`` (``ParallelAgent``: Flash + Flash)
        2. ``outline_architect_agent`` (``LlmAgent``: Pro, ``ArticleOutline`` schema)
        3. ``technical_writer_agent`` (``LlmAgent``: Pro, ``BlogDraftArtifact`` schema)
        4. ``editorial_refinement_loop`` (``LoopAgent``: Pro Critic + Pro Reviser)
        5. ``publishing_specialist_agent`` (``LlmAgent``: Flash, HITL confirmation tools)
    """
    active_router = router or ModelRouter()
    return SequentialAgent(
        name="blog_production_pipeline",
        description=(
            "End-to-end automated technical blog production workflow: parallel research, "
            "structured outlining, drafting, self-eval critique loop, and HITL publishing."
        ),
        sub_agents=[
            build_parallel_research_stage(active_router),
            build_outline_architect_agent(active_router),
            build_technical_writer_agent(active_router),
            build_editorial_refinement_loop(active_router, max_iterations=2),
            build_publishing_specialist_agent(active_router),
        ],
    )


def build_root_coordinator(router: ModelRouter | None = None) -> LlmAgent:
    """Create the root ``inkflow_coordinator`` agent (Flash tier) routing user requests."""
    active_router = router or ModelRouter()
    return LlmAgent(
        name="inkflow_coordinator",
        model=active_router.model_for(TaskComplexity.COORDINATOR_TRIAGE),
        description=(
            "Top-level editorial coordinator that routes requests across full blog production, "
            "brand/memory lookups, and HITL-gated CMS publishing."
        ),
        static_instruction=STATIC_EDITORIAL_CONSTITUTION,
        instruction=COORDINATOR_INSTRUCTION,
        tools=[recall_editorial_memory],
        sub_agents=[
            build_blog_production_pipeline(active_router),
            build_brand_strategist_agent(active_router, name="quick_brand_advisor_agent"),
            build_publishing_specialist_agent(active_router, name="direct_publishing_agent"),
        ],
    )
