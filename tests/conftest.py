"""Shared pytest fixtures for InkFlow unit and integration tests."""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from inkflow.memory.memory_service import (
    PersistentVectorMemoryService,
    set_local_vector_memory_service,
)
from inkflow.tools.synthetic_store import SyntheticEditorialStore, reset_synthetic_store


@pytest.fixture(autouse=True)
def clean_synthetic_store() -> Iterator[SyntheticEditorialStore]:
    """Reset the synthetic draft/publication store before every test."""
    store = reset_synthetic_store()
    yield store


@pytest.fixture()
def temp_memory_service(tmp_path) -> Iterator[PersistentVectorMemoryService]:
    """Provide an isolated SQLite persistent vector memory store for each test."""
    db_file = str(tmp_path / "test_editorial_memory.db")
    service = PersistentVectorMemoryService(db_path=db_file)
    set_local_vector_memory_service(service)
    yield service
    service.close()


@pytest.fixture()
def high_quality_markdown_draft() -> str:
    """Return a synthetic, citation-grounded engineering blog draft passing all gates."""
    return (
        "# Designing Resilient Multi-Agent Editorial Pipelines with Google ADK\n\n"
        "## Architecture\n"
        "Modern AI publishing workflows benefit from separating retrieval, planning, "
        "drafting, critique, and publishing into dedicated specialist agents instead of "
        "monolithic prompts [SRC-101]. Coordinator, Parallel, Sequential, and Loop "
        "orchestration patterns reduce tool-selection failures while keeping execution "
        "predictable and auditable across complex multi-step pipelines [SRC-101]. "
        "By separating structured JSON output agents from tool-calling agents, teams "
        "eliminate schema-tool contention while keeping handoffs deterministic across "
        "every stage of the editorial lifecycle [SRC-101]. Strategic model routing "
        "dispatches rapid lookups, triage decisions, and event compaction to Flash-tier "
        "models while reserving Pro-tier models for deep synthesis, outlining, and "
        "multi-criteria review [SRC-102]. This hybrid allocation cuts median latency and "
        "inference token spend without sacrificing technical depth or citation accuracy "
        "[SRC-102].\n\n"
        "## Implementation\n"
        "To keep long editorial sessions bounded, configure sliding-window event "
        "compaction alongside static prompt caching for the editorial constitution "
        "[SRC-103]. Persistent relational sessions paired with a durable semantic vector "
        "store allow authors to resume work across restarts without repeating style "
        "preferences or prior editorial corrections [SRC-103]. Offload session-to-memory "
        "vector persistence onto an asynchronous background queue so authors never wait "
        "on consolidation latency during interactive sessions [SRC-103]. Attach "
        "structured JSON logging with active PII redaction and linked OpenTelemetry "
        "spans that compare intended actions against verified outcomes across every step "
        "[SRC-104]. High-stakes public releases require resumable Human-in-the-Loop "
        "confirmation checkpoints backed by automated self-evaluation scorecards [SRC-105]. "
        "Finally, provision least-privilege IAM, Secret Manager, Cloud SQL, and Cloud Run "
        "through Terraform while gating every pull request with automated golden "
        "trajectory evaluations [SRC-106].\n\n"
        "```python\n"
        "from google.adk.apps import App, ResumabilityConfig\n"
        "from google.adk.apps.app import EventsCompactionConfig\n\n"
        "app = App(\n"
        "    name='inkflow',\n"
        "    root_agent=coordinator,\n"
        "    events_compaction_config=EventsCompactionConfig(compaction_interval=4, overlap_size=1),\n"
        "    resumability_config=ResumabilityConfig(is_resumable=True),\n"
        ")\n"
        "```\n\n"
        "## Takeaways\n"
        "- Pair ParallelAgent research fan-out with schema-enforced outline and draft agents [SRC-101].\n"
        "- Route lightweight dispatch to Flash and synthesis to Pro for optimal cost and quality [SRC-102].\n"
        "- Enforce automated golden trajectory evals and Terraform IaC in CI/CD before launch [SRC-106].\n"
        "- Gate public CMS publishing behind self-evaluation scorecards and explicit human approval [SRC-105].\n"
    )
