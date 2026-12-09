"""Parallel research stage: concurrent topic verification and brand/memory retrieval (Flash tier)."""

from __future__ import annotations

from google.adk.agents import LlmAgent, ParallelAgent

from inkflow.config.model_router import ModelRouter, TaskComplexity
from inkflow.prompts.constitution import (
    BRAND_STRATEGIST_INSTRUCTION,
    STATIC_EDITORIAL_CONSTITUTION,
    TOPIC_RESEARCHER_INSTRUCTION,
)
from inkflow.tools.memory_tools import recall_editorial_memory
from inkflow.tools.research_tools import (
    retrieve_brand_style_guidelines,
    search_verified_topic_sources,
)


def build_topic_researcher_agent(router: ModelRouter | None = None) -> LlmAgent:
    """Create the Flash-tier ``topic_researcher_agent`` for fast curated source lookup."""
    active_router = router or ModelRouter()
    return LlmAgent(
        name="topic_researcher_agent",
        model=active_router.model_for(TaskComplexity.TOPIC_RESEARCH),
        description=(
            "Searches the verified editorial knowledge base for grounded technical facts "
            "and returns ranked [SRC-XXX] references."
        ),
        static_instruction=STATIC_EDITORIAL_CONSTITUTION,
        instruction=TOPIC_RESEARCHER_INSTRUCTION,
        tools=[search_verified_topic_sources],
        output_key="raw_research_findings",
    )


def build_brand_strategist_agent(
    router: ModelRouter | None = None,
    *,
    name: str = "brand_strategist_agent",
) -> LlmAgent:
    """Create the Flash-tier brand & memory strategist agent."""
    active_router = router or ModelRouter()
    return LlmAgent(
        name=name,
        model=active_router.model_for(TaskComplexity.BRAND_GUIDELINE_LOOKUP),
        description=(
            "Retrieves target audience brand guidelines and recalls past author preferences "
            "from persistent editorial memory."
        ),
        static_instruction=STATIC_EDITORIAL_CONSTITUTION,
        instruction=BRAND_STRATEGIST_INSTRUCTION,
        tools=[retrieve_brand_style_guidelines, recall_editorial_memory],
        output_key="brand_brief",
    )


def build_parallel_research_stage(router: ModelRouter | None = None) -> ParallelAgent:
    """Fan out topic research and brand/memory lookups concurrently via ``ParallelAgent``."""
    active_router = router or ModelRouter()
    return ParallelAgent(
        name="research_and_guidelines_stage",
        description=(
            "Runs verified source search and brand/memory retrieval in parallel to minimize "
            "end-to-end research latency."
        ),
        sub_agents=[
            build_topic_researcher_agent(active_router),
            build_brand_strategist_agent(active_router),
        ],
    )
