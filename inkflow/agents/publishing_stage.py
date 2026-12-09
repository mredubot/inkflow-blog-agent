"""Publishing specialist stage with ADK HITL FunctionTool confirmation hooks (Flash tier)."""

from __future__ import annotations

from google.adk.agents import LlmAgent
from google.adk.tools import FunctionTool

from inkflow.config.model_router import ModelRouter, TaskComplexity
from inkflow.hitl.confirmation import (
    requires_publish_confirmation,
    requires_social_campaign_confirmation,
)
from inkflow.prompts.constitution import (
    PUBLISHING_SPECIALIST_INSTRUCTION,
    STATIC_EDITORIAL_CONSTITUTION,
)
from inkflow.tools.editorial_tools import evaluate_draft_self_score
from inkflow.tools.publishing_tools import (
    publish_blog_post_to_cms,
    schedule_social_distribution_campaign,
)


def build_publishing_specialist_agent(
    router: ModelRouter | None = None,
    *,
    name: str = "publishing_specialist_agent",
) -> LlmAgent:
    """Create the Flash-tier publishing specialist agent with HITL confirmation hooks.

    Wraps both ``publish_blog_post_to_cms`` and ``schedule_social_distribution_campaign``
    in ADK ``FunctionTool(..., require_confirmation=...)`` so irreversible external
    publications pause for explicit human approval before executing.
    """
    active_router = router or ModelRouter()

    hitl_publish_tool = FunctionTool(
        func=publish_blog_post_to_cms,
        require_confirmation=requires_publish_confirmation,
    )
    hitl_social_tool = FunctionTool(
        func=schedule_social_distribution_campaign,
        require_confirmation=requires_social_campaign_confirmation,
    )

    return LlmAgent(
        name=name,
        model=active_router.model_for(TaskComplexity.PUBLISHING_DISPATCH),
        description=(
            "Publishes quality-verified blog drafts to the CMS and schedules social "
            "distribution campaigns under mandatory Human-in-the-Loop confirmation."
        ),
        static_instruction=STATIC_EDITORIAL_CONSTITUTION,
        instruction=PUBLISHING_SPECIALIST_INSTRUCTION,
        tools=[
            evaluate_draft_self_score,
            hitl_publish_tool,
            hitl_social_tool,
        ],
        output_key="publication_summary",
    )
