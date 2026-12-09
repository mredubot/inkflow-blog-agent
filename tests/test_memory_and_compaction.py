"""Tests for Category 2: Context & Memory (compaction, persistent vector store, async queue)."""

from __future__ import annotations

import asyncio
import time
from types import SimpleNamespace

import pytest

from inkflow.memory.async_consolidator import AsyncMemoryConsolidator
from inkflow.memory.compaction import SlidingWindowCompactor
from inkflow.memory.memory_service import PersistentVectorMemoryService
from inkflow.prompts.constitution import STATIC_EDITORIAL_CONSTITUTION
from inkflow.tools.memory_tools import recall_editorial_memory


def test_editorial_constitution_defines_persona_rules_and_boundaries() -> None:
    """Verify the static Editorial Constitution covers persona, grounding, PII, and HITL."""
    text = STATIC_EDITORIAL_CONSTITUTION
    assert "Zero Fabricated Citations" in text
    assert "Privacy & PII Hygiene" in text
    assert "Human-in-the-Loop" in text
    assert "Guided Error Recovery Protocol" in text
    assert "Anti-Injection" in text


def test_sliding_window_compactor_reduces_token_bloat_while_preserving_recent_turns() -> None:
    """Older turns are summarized into a single system digest once token budget is exceeded."""
    compactor = SlidingWindowCompactor(max_tokens=120, retain_recent_turns=2)
    messages = [
        {"role": "user", "content": f"Turn {i}: " + ("detailed technical context " * 15)}
        for i in range(8)
    ]

    outcome = compactor.compact(messages)
    assert outcome.was_compacted is True
    assert outcome.original_count == 8
    assert outcome.compacted_count == 3  # 1 digest + 2 retained recent turns
    assert outcome.estimated_tokens_after < outcome.estimated_tokens_before
    assert outcome.compacted_messages[0]["role"] == "system"
    assert "Compacted conversation summary" in outcome.compacted_messages[0]["content"]
    assert "Turn 7" in outcome.compacted_messages[-1]["content"]


def test_persistent_vector_memory_persists_across_restarts_and_scrubs_pii(tmp_path) -> None:
    """Memories survive SQLite reopen and scrub PII before hitting disk."""
    db_file = str(tmp_path / "persisted_memory.db")

    service_a = PersistentVectorMemoryService(db_path=db_file)
    res = service_a.store_memory_sync(
        app_name="inkflow",
        user_id="author_42",
        text=(
            "Always prefer Python ADK code snippets with OpenTelemetry examples. "
            "Do not email jane.doe@example.com or dial 415-555-0199."
        ),
        category="author_preference",
    )
    assert res["stored"] is True
    assert res["pii_redacted_count"] >= 2
    assert "jane.doe@example.com" not in res["summary"]
    assert "415-555-0199" not in res["summary"]
    service_a.close()

    # Reopen from disk to prove durable persistence across process restarts
    service_b = PersistentVectorMemoryService(db_path=db_file)
    try:
        matches = service_b.query_memories_sync(
            app_name="inkflow",
            user_id="author_42",
            query="Python ADK OpenTelemetry code snippets",
            top_k=3,
        )
        assert len(matches) == 1
        assert "[REDACTED_EMAIL_ADDRESS]" in matches[0]["summary"]
        assert "[REDACTED_PHONE_NUMBER]" in matches[0]["summary"]
        assert matches[0]["similarity_score"] > 0.5
    finally:
        service_b.close()


def test_recall_editorial_memory_tool_returns_persisted_entries(
    temp_memory_service: PersistentVectorMemoryService,
) -> None:
    """Tool recall_editorial_memory retrieves stored author preferences via strict schema."""
    temp_memory_service.store_memory_sync(
        app_name="inkflow",
        user_id="author_7",
        text="Prefer concise architecture diagrams and Terraform deployment checklists.",
        category="formatting_preference",
    )
    result = recall_editorial_memory(
        query="architecture diagrams Terraform",
        user_id="author_7",
        top_k=3,
    )
    assert result["status"] == "success"
    assert len(result["memories"]) == 1
    assert "Terraform" in result["memories"][0]["summary"]


@pytest.mark.asyncio
async def test_async_memory_consolidator_enqueues_without_blocking_ui() -> None:
    """Expensive memory consolidation executes asynchronously in a background asyncio task."""
    processed_sessions: list[str] = []

    class SlowMemoryService:
        async def add_session_to_memory(self, session) -> None:
            await asyncio.sleep(0.15)
            processed_sessions.append(session.id)

        async def search_memory(self, *, app_name: str, user_id: str, query: str):
            return SimpleNamespace(memories=[])

    consolidator = AsyncMemoryConsolidator(memory_service=SlowMemoryService())  # type: ignore[arg-type]
    fake_session = SimpleNamespace(id="sess-async-01", app_name="inkflow", user_id="author_1", events=[])

    start = time.perf_counter()
    job = consolidator.enqueue_session(fake_session)
    enqueue_elapsed = time.perf_counter() - start

    # Enqueue must return immediately without awaiting the 150ms consolidation sleep
    assert job is not None
    assert enqueue_elapsed < 0.05
    assert processed_sessions == []

    await consolidator.drain(timeout_seconds=2.0)
    assert processed_sessions == ["sess-async-01"]
    assert consolidator.completed_jobs == 1
    assert consolidator.failed_jobs == 0
    await consolidator.shutdown()
