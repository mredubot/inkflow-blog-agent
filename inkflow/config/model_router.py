"""Strategic Model Routing for InkFlow multi-agent workloads.

Routes low-latency, structured tool-dispatch and summarization workloads to
Gemini Flash models while reserving Gemini Pro models for deep editorial
synthesis, architectural outlining, citation verification critique, and
high-precision self-evaluation.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from inkflow.config.settings import InkFlowSettings, get_settings


class ModelTier(str, Enum):
    """Cost-latency vs. reasoning-depth model tiers."""

    FAST_FLASH = "fast_flash"
    DEEP_PRO = "deep_pro"


class TaskComplexity(str, Enum):
    """Canonical editorial pipeline task types mapped to model tiers."""

    COORDINATOR_TRIAGE = "coordinator_triage"
    TOPIC_RESEARCH = "topic_research"
    BRAND_GUIDELINE_LOOKUP = "brand_guideline_lookup"
    HISTORY_COMPACTION = "history_compaction"
    PUBLISHING_DISPATCH = "publishing_dispatch"
    OUTLINE_ARCHITECTURE = "outline_architecture"
    LONG_FORM_DRAFTING = "long_form_drafting"
    EDITORIAL_CRITIQUE = "editorial_critique"
    TARGETED_REVISION = "targeted_revision"
    QUALITY_SELF_EVAL = "quality_self_eval"


@dataclass(frozen=True)
class RoutingDecision:
    """Auditable record explaining why a specific Gemini model was selected."""

    task: TaskComplexity
    tier: ModelTier
    model_name: str
    rationale: str


_FLASH_TASKS: frozenset[TaskComplexity] = frozenset(
    {
        TaskComplexity.COORDINATOR_TRIAGE,
        TaskComplexity.TOPIC_RESEARCH,
        TaskComplexity.BRAND_GUIDELINE_LOOKUP,
        TaskComplexity.HISTORY_COMPACTION,
        TaskComplexity.PUBLISHING_DISPATCH,
    }
)

_PRO_TASKS: frozenset[TaskComplexity] = frozenset(
    {
        TaskComplexity.OUTLINE_ARCHITECTURE,
        TaskComplexity.LONG_FORM_DRAFTING,
        TaskComplexity.EDITORIAL_CRITIQUE,
        TaskComplexity.TARGETED_REVISION,
        TaskComplexity.QUALITY_SELF_EVAL,
    }
)


class ModelRouter:
    """Selects the optimal Gemini model tier based on task profile and payload complexity.

    Flash is selected for fast routing, parallel retrieval, compaction, and
    deterministic tool execution; Pro is selected for complex planning,
    long-form technical writing, critique, and large context synthesis.
    """

    def __init__(self, settings: InkFlowSettings | None = None) -> None:
        self._settings = settings or get_settings()

    def route(
        self,
        task: TaskComplexity,
        *,
        estimated_input_tokens: int = 0,
        require_deep_reasoning: bool = False,
    ) -> RoutingDecision:
        """Compute the model selection decision for an agent or workflow step.

        Args:
            task: Semantic pipeline task being executed.
            estimated_input_tokens: Approximate prompt size; requests exceeding
                12,000 tokens automatically escalate to the Pro tier for long-context
                coherence.
            require_deep_reasoning: Explicit caller override requesting Pro reasoning.

        Returns:
            ``RoutingDecision`` containing selected model identifier and audit rationale.
        """
        if require_deep_reasoning:
            return RoutingDecision(
                task=task,
                tier=ModelTier.DEEP_PRO,
                model_name=self._settings.reasoning_model,
                rationale="Explicit deep-reasoning override requested Pro tier.",
            )

        if task in _PRO_TASKS:
            return RoutingDecision(
                task=task,
                tier=ModelTier.DEEP_PRO,
                model_name=self._settings.reasoning_model,
                rationale=(
                    f"Task '{task.value}' requires structured planning, technical synthesis, "
                    "or multi-criteria critique."
                ),
            )

        if estimated_input_tokens >= 12000:
            return RoutingDecision(
                task=task,
                tier=ModelTier.DEEP_PRO,
                model_name=self._settings.reasoning_model,
                rationale=(
                    f"Prompt size ({estimated_input_tokens} tokens) crossed long-context "
                    "escalation threshold (12000); escalated to Pro tier."
                ),
            )

        if task in _FLASH_TASKS:
            return RoutingDecision(
                task=task,
                tier=ModelTier.FAST_FLASH,
                model_name=self._settings.fast_model,
                rationale=(
                    f"Task '{task.value}' is latency-sensitive retrieval, dispatch, "
                    "or summarization suited for Flash tier."
                ),
            )

        return RoutingDecision(
            task=task,
            tier=ModelTier.FAST_FLASH,
            model_name=self._settings.fast_model,
            rationale="Defaulting unspecified lightweight task to Flash tier.",
        )

    def model_for(self, task: TaskComplexity) -> str:
        """Convenience helper returning the resolved Gemini model name for a task."""
        return self.route(task).model_name
