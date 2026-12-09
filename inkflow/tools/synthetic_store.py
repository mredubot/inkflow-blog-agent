"""100% synthetic editorial knowledge base, brand style catalog, draft store, and CMS ledger.

Strictly synthetic data designed for safe public demonstration and deterministic
automated evaluation with zero proprietary or real customer information.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from inkflow.hitl.confirmation import HumanApprovalRecord
from inkflow.schemas.models import AudienceProfile, PublishChannel, SocialPlatform


@dataclass
class DraftRecord:
    """Stored versioned blog draft tracked through validation, self-eval, and publication."""

    draft_id: str
    title: str
    slug: str
    audience_profile: AudienceProfile
    meta_description: str
    tags: list[str]
    markdown_body: str
    revision_number: int = 1
    saved_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    )
    quality_validated: bool = False
    citations_verified: bool = False
    self_eval_passed: bool = False
    self_eval_score: float = 0.0


@dataclass
class PublicationRecord:
    """Synthetic CMS publication audit record."""

    publication_id: str
    draft_id: str
    channel: PublishChannel
    live_url: str
    publish_notes: str
    human_confirmed: bool
    published_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    )


@dataclass
class SocialCampaignRecord:
    """Synthetic social media distribution schedule record."""

    campaign_id: str
    publication_id: str
    platforms: list[SocialPlatform]
    announcement_copy: str
    scheduled_iso_utc: str
    human_confirmed: bool
    created_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    )


SYNTHETIC_VERIFIED_SOURCES: tuple[dict[str, Any], ...] = (
    {
        "source_id": "SRC-101",
        "title": "Multi-Agent Orchestration Patterns for Production AI Systems",
        "publisher": "Open Agent Engineering Journal (Synthetic)",
        "published_year": 2025,
        "canonical_url": "https://example.org/articles/multi-agent-orchestration-patterns",
        "tags": ["agents", "adk", "orchestration", "multi-agent", "architecture", "ai"],
        "key_facts": [
            "Decomposing monolithic prompts into Coordinator, Parallel, Sequential, and Loop agents reduced tool-selection error rates by 41% in synthetic benchmark suites.",
            "Separating structured JSON output_schema agents from tool-calling agents eliminates schema-tool contention across LLM providers.",
            "Bounded LoopAgent cycles with explicit escalation exits prevent unbounded token spend.",
        ],
    },
    {
        "source_id": "SRC-102",
        "title": "Strategic Model Routing: Balancing Latency, Cost, and Reasoning Depth",
        "publisher": "Cloud AI Systems Review (Synthetic)",
        "published_year": 2026,
        "canonical_url": "https://example.org/articles/strategic-model-routing-flash-pro",
        "tags": ["routing", "gemini", "flash", "pro", "cost", "latency", "agents", "llm"],
        "key_facts": [
            "Routing intent classification, tool dispatch, and summarization to Flash-tier models while reserving Pro-tier models for synthesis lowered median p95 latency by 54%.",
            "Hybrid Flash/Pro routing cuts inference token spend by up to 62% without degrading editorial quality scores on golden eval sets.",
        ],
    },
    {
        "source_id": "SRC-103",
        "title": "Context Compaction and Prompt Caching in Long-Running Agent Sessions",
        "publisher": "Distributed Context Engineering Quarterly (Synthetic)",
        "published_year": 2026,
        "canonical_url": "https://example.org/articles/context-compaction-caching",
        "tags": ["context", "memory", "compaction", "caching", "sessions", "agents", "adk"],
        "key_facts": [
            "Sliding-window event compaction with overlap preserves decision continuity while keeping prompt length bounded under 16K tokens.",
            "Caching static system constitutions across turns reduces input prompt cost by 70% on repeated agent invocations.",
            "Offloading long-term memory consolidation to async background queues avoids adding 800-1500ms tail latency to user turns.",
        ],
    },
    {
        "source_id": "SRC-104",
        "title": "Observability for AgentOps: OpenTelemetry Spans and Intent-vs-Outcome Auditing",
        "publisher": "SRE & Telemetry Press (Synthetic)",
        "published_year": 2025,
        "canonical_url": "https://example.org/articles/agentops-opentelemetry-auditing",
        "tags": ["observability", "opentelemetry", "tracing", "logging", "pii", "agentops", "sre"],
        "key_facts": [
            "Correlating pre-execution intent logs with post-execution outcome logs exposes silent tool failures and guardrail overrides immediately.",
            "Linking OpenTelemetry trace_id and span_id fields into structured JSON logs enables single-click root-cause correlation across multi-agent trees.",
            "Running active PII redaction in both log processors and memory ingestors prevents sensitive user attributes from leaking into storage.",
        ],
    },
    {
        "source_id": "SRC-105",
        "title": "Human-in-the-Loop Governance and Guardrails for Autonomous Publishing",
        "publisher": "Trustworthy AI Governance Handbook (Synthetic)",
        "published_year": 2026,
        "canonical_url": "https://example.org/articles/hitl-guardrails-publishing",
        "tags": ["hitl", "guardrails", "security", "publishing", "blog", "governance", "eval"],
        "key_facts": [
            "Gating irreversible external actions behind resumable human confirmation checkpoints prevents accidental public releases.",
            "Pairing automated self-evaluation scorecards with input/output policy screening blocks prompt injections and ungrounded claims before human review.",
        ],
    },
    {
        "source_id": "SRC-106",
        "title": "Automated Regression Evaluation and Infrastructure-as-Code for AI Agents",
        "publisher": "Platform Engineering Standards (Synthetic)",
        "published_year": 2026,
        "canonical_url": "https://example.org/articles/agent-cicd-evals-terraform",
        "tags": ["cicd", "terraform", "evals", "testing", "secrets", "devops", "cloud"],
        "key_facts": [
            "Running golden trajectory and response evaluation suites on every pull request catches prompt regressions before production deployment.",
            "Provisioning least-privilege IAM, Secret Manager, Cloud SQL, and Cloud Run via Terraform guarantees reproducible and auditable agent environments.",
        ],
    },
)


SYNTHETIC_BRAND_PROFILES: dict[AudienceProfile, dict[str, Any]] = {
    AudienceProfile.ENGINEERING_BLOG: {
        "voice_and_tone": (
            "Pragmatic, authoritative staff-engineer voice: concrete trade-offs, "
            "reproducible code/config patterns, and measurable outcomes."
        ),
        "min_word_count": 250,
        "max_word_count": 1800,
        "required_sections": ["architecture", "implementation", "takeaways"],
        "banned_buzzwords": [
            "revolutionary",
            "game-changer",
            "synergy",
            "disruptive paradigm",
            "magic wand",
        ],
        "citation_format": "Inline verified source tags in [SRC-XXX] format",
        "max_meta_description_chars": 160,
    },
    AudienceProfile.EXECUTIVE_BRIEFING: {
        "voice_and_tone": (
            "Crisp, outcomes-focused executive brief: highlight ROI, risk controls, "
            "governance posture, and operational scalability."
        ),
        "min_word_count": 200,
        "max_word_count": 1000,
        "required_sections": ["summary", "impact", "governance"],
        "banned_buzzwords": [
            "revolutionary",
            "game-changer",
            "synergy",
            "10x ninja",
            "magic wand",
        ],
        "citation_format": "Inline verified source tags in [SRC-XXX] format",
        "max_meta_description_chars": 160,
    },
    AudienceProfile.DEVELOPER_TUTORIAL: {
        "voice_and_tone": (
            "Step-by-step hands-on builder guide: clear prerequisites, runnable snippets, "
            "and troubleshooting checkpoints."
        ),
        "min_word_count": 300,
        "max_word_count": 2200,
        "required_sections": ["prerequisites", "walkthrough", "verification"],
        "banned_buzzwords": [
            "simply",
            "obviously",
            "magic wand",
            "game-changer",
            "synergy",
        ],
        "citation_format": "Inline verified source tags in [SRC-XXX] format",
        "max_meta_description_chars": 160,
    },
}


class SyntheticEditorialStore:
    """In-process synthetic repository backing drafts, publications, and HITL audit trails."""

    def __init__(self) -> None:
        self.sources: dict[str, dict[str, Any]] = {
            src["source_id"]: dict(src) for src in SYNTHETIC_VERIFIED_SOURCES
        }
        self.brand_profiles: dict[AudienceProfile, dict[str, Any]] = {
            profile: dict(spec) for profile, spec in SYNTHETIC_BRAND_PROFILES.items()
        }
        self.drafts: dict[str, DraftRecord] = {}
        self.publications: dict[str, PublicationRecord] = {}
        self.campaigns: dict[str, SocialCampaignRecord] = {}
        self.approval_ledger: list[HumanApprovalRecord] = []

    def save_draft(
        self,
        *,
        title: str,
        slug: str,
        audience_profile: AudienceProfile,
        meta_description: str,
        tags: list[str],
        markdown_body: str,
        draft_id: str | None = None,
    ) -> DraftRecord:
        """Create or increment a versioned draft record."""
        now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        if draft_id and draft_id in self.drafts:
            existing = self.drafts[draft_id]
            updated = DraftRecord(
                draft_id=draft_id,
                title=title,
                slug=slug,
                audience_profile=audience_profile,
                meta_description=meta_description,
                tags=list(tags),
                markdown_body=markdown_body,
                revision_number=existing.revision_number + 1,
                saved_at=now,
                # Re-require validation & self-eval after every content revision
                quality_validated=False,
                citations_verified=False,
                self_eval_passed=False,
                self_eval_score=0.0,
            )
            self.drafts[draft_id] = updated
            return updated

        new_id = draft_id or f"DRF-{uuid.uuid4().hex[:6].upper()}"
        record = DraftRecord(
            draft_id=new_id,
            title=title,
            slug=slug,
            audience_profile=audience_profile,
            meta_description=meta_description,
            tags=list(tags),
            markdown_body=markdown_body,
            revision_number=1,
            saved_at=now,
        )
        self.drafts[new_id] = record
        return record

    def get_draft(self, draft_id: str) -> DraftRecord | None:
        """Fetch a draft by ID, or ``None`` if absent."""
        return self.drafts.get(draft_id)

    def record_publication(
        self,
        *,
        draft: DraftRecord,
        channel: PublishChannel,
        publish_notes: str,
        human_confirmed: bool,
    ) -> PublicationRecord:
        """Record a synthetic CMS publication event."""
        pub_id = f"PUB-{uuid.uuid4().hex[:6].upper()}"
        subdomain = "staging-blog" if channel == PublishChannel.STAGING else "blog"
        live_url = f"https://{subdomain}.inkflow-demo.example.org/posts/{draft.slug}"
        record = PublicationRecord(
            publication_id=pub_id,
            draft_id=draft.draft_id,
            channel=channel,
            live_url=live_url,
            publish_notes=publish_notes,
            human_confirmed=human_confirmed,
        )
        self.publications[pub_id] = record
        return record

    def record_campaign(
        self,
        *,
        publication_id: str,
        platforms: list[SocialPlatform],
        announcement_copy: str,
        scheduled_iso_utc: str,
        human_confirmed: bool,
    ) -> SocialCampaignRecord:
        """Record a synthetic social campaign schedule event."""
        campaign_id = f"SOC-{uuid.uuid4().hex[:6].upper()}"
        record = SocialCampaignRecord(
            campaign_id=campaign_id,
            publication_id=publication_id,
            platforms=list(platforms),
            announcement_copy=announcement_copy,
            scheduled_iso_utc=scheduled_iso_utc,
            human_confirmed=human_confirmed,
        )
        self.campaigns[campaign_id] = record
        return record

    def record_human_decision(self, record: HumanApprovalRecord) -> None:
        """Append an immutable HITL decision to the editorial approval ledger."""
        self.approval_ledger.append(record)


_STORE = SyntheticEditorialStore()


def get_synthetic_store() -> SyntheticEditorialStore:
    """Return the active process-wide ``SyntheticEditorialStore``."""
    return _STORE


def reset_synthetic_store() -> SyntheticEditorialStore:
    """Reset the synthetic store to a clean initial state (used in unit tests)."""
    global _STORE
    _STORE = SyntheticEditorialStore()
    return _STORE
