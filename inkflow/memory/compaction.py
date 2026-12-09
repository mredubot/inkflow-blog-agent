"""Context bloat management via ADK EventsCompactionConfig, ContextCacheConfig, and token windows."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from google.adk.agents.context_cache_config import ContextCacheConfig
from google.adk.apps.app import EventsCompactionConfig
from google.adk.apps.llm_event_summarizer import LlmEventSummarizer
from google.adk.models import Gemini

from inkflow.config.model_router import ModelRouter, TaskComplexity
from inkflow.config.settings import InkFlowSettings, get_settings


def build_events_compaction_config(
    settings: InkFlowSettings | None = None,
    router: ModelRouter | None = None,
) -> EventsCompactionConfig:
    """Construct ADK ``EventsCompactionConfig`` using Flash-tier summarization.

    Uses both sliding-window triggers (``compaction_interval`` + ``overlap_size``)
    and a token ceiling (``token_threshold``) so multi-turn editorial sessions
    never overflow context limits while preserving full raw history in SQL storage.
    """
    cfg = settings or get_settings()
    active_router = router or ModelRouter(cfg)
    summarizer_model = active_router.model_for(TaskComplexity.HISTORY_COMPACTION)

    return EventsCompactionConfig(
        compaction_interval=cfg.compaction_interval,
        overlap_size=cfg.compaction_overlap,
        token_threshold=cfg.compaction_token_threshold,
        summarizer=LlmEventSummarizer(llm=Gemini(model=summarizer_model)),
    )


def build_context_cache_config(
    settings: InkFlowSettings | None = None,
) -> ContextCacheConfig:
    """Construct ADK ``ContextCacheConfig`` to cache static Editorial Constitution prompts."""
    cfg = settings or get_settings()
    return ContextCacheConfig(
        min_tokens=cfg.context_cache_min_tokens,
        ttl_seconds=cfg.context_cache_ttl_seconds,
        cache_intervals=cfg.context_cache_intervals,
    )


@dataclass(frozen=True)
class CompactionOutcome:
    """Deterministic summary produced by ``SlidingWindowCompactor``."""

    compacted_messages: list[dict[str, str]]
    original_count: int
    compacted_count: int
    estimated_tokens_before: int
    estimated_tokens_after: int
    was_compacted: bool


class SlidingWindowCompactor:
    """Deterministic token-budget sliding window compactor for pre-flight context trimming.

    Complements ADK's ``EventsCompactionConfig`` by providing an offline-verifiable
    summarization & truncation pass when token budgets are exceeded.
    """

    def __init__(
        self,
        *,
        max_tokens: int = 4000,
        retain_recent_turns: int = 4,
    ) -> None:
        self._max_tokens = max_tokens
        self._retain_recent_turns = retain_recent_turns

    @staticmethod
    def estimate_tokens(text: str) -> int:
        """Fast heuristic token estimator (~4 chars per token)."""
        return max(1, (len(text) + 3) // 4) if text else 0

    def compact(self, messages: list[dict[str, Any]]) -> CompactionOutcome:
        """Compact older conversation turns into a single rolling digest when over budget."""
        normalized = [
            {"role": str(m.get("role", "user")), "content": str(m.get("content", ""))}
            for m in messages
        ]
        tokens_before = sum(self.estimate_tokens(m["content"]) for m in normalized)

        if tokens_before <= self._max_tokens or len(normalized) <= self._retain_recent_turns:
            return CompactionOutcome(
                compacted_messages=normalized,
                original_count=len(normalized),
                compacted_count=len(normalized),
                estimated_tokens_before=tokens_before,
                estimated_tokens_after=tokens_before,
                was_compacted=False,
            )

        older = normalized[: -self._retain_recent_turns]
        recent = normalized[-self._retain_recent_turns :]

        digest_lines = [
            f"- {turn['role']}: {turn['content'][:140].strip()}"
            for turn in older
            if turn["content"].strip()
        ]
        digest_message = {
            "role": "system",
            "content": (
                f"[Compacted conversation summary covering {len(older)} earlier turns]\n"
                + "\n".join(digest_lines[:12])
            ),
        }

        compacted = [digest_message, *recent]
        tokens_after = sum(self.estimate_tokens(m["content"]) for m in compacted)

        return CompactionOutcome(
            compacted_messages=compacted,
            original_count=len(normalized),
            compacted_count=len(compacted),
            estimated_tokens_before=tokens_before,
            estimated_tokens_after=tokens_after,
            was_compacted=True,
        )
