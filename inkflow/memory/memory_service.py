"""Persistent semantic memory services implementing ADK ``BaseMemoryService``.

- **Production**: Connects to Google Cloud **Vertex AI Agent Engine Memory Bank**
  via ``VertexAiMemoryBankService`` when ``INKFLOW_AGENT_ENGINE_ID`` is set.
- **Local / Offline**: Uses ``PersistentVectorMemoryService``, a durable SQLite
  vector store storing normalized dense embeddings with cosine-similarity search
  and mandatory pre-storage PII redaction.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import math
import re
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from google.adk.memory import VertexAiMemoryBankService
from google.adk.memory.base_memory_service import BaseMemoryService, SearchMemoryResponse
from google.adk.memory.memory_entry import MemoryEntry
from google.adk.sessions.session import Session
from google.genai import types

from inkflow.config.settings import InkFlowSettings, get_settings
from inkflow.observability.logging import get_logger
from inkflow.observability.pii_redactor import PIIRedactor, get_pii_redactor

_TOKEN_RE = re.compile(r"[a-z0-9_]{2,}")
_VECTOR_DIM = 128


def _embed_text(text: str, dim: int = _VECTOR_DIM) -> list[float]:
    """Compute a deterministic L2-normalized feature-hashed dense vector embedding.

    Enables fast, zero-external-API semantic similarity retrieval in local SQLite
    while preserving the exact vector-store interface used in production.
    """
    vector = [0.0] * dim
    tokens = _TOKEN_RE.findall(text.lower())
    if not tokens:
        return vector

    # Unigrams + bigrams for richer topical overlap
    features = list(tokens) + [f"{tokens[i]}_{tokens[i + 1]}" for i in range(len(tokens) - 1)]
    for feature in features:
        digest = hashlib.sha256(feature.encode("utf-8")).digest()
        bucket = int.from_bytes(digest[:4], "big") % dim
        sign = 1.0 if (digest[4] & 1) == 0 else -1.0
        vector[bucket] += sign

    norm = math.sqrt(sum(v * v for v in vector))
    if norm == 0.0:
        return vector
    return [v / norm for v in vector]


def _cosine_similarity(vec_a: list[float], vec_b: list[float]) -> float:
    """Compute cosine similarity in ``[0.0, 1.0]`` between normalized vectors."""
    if not vec_a or not vec_b or len(vec_a) != len(vec_b):
        return 0.0
    dot = sum(a * b for a, b in zip(vec_a, vec_b, strict=True))
    return max(0.0, min(1.0, (dot + 1.0) / 2.0))


class PersistentVectorMemoryService(BaseMemoryService):
    """SQLite-backed persistent vector memory store implementing ADK ``BaseMemoryService``.

    Every memory snippet is actively scrubbed by ``PIIRedactor`` before persistence.
    """

    def __init__(
        self,
        *,
        db_path: str = "./.inkflow_data/editorial_memory.db",
        redactor: PIIRedactor | None = None,
    ) -> None:
        self._db_path = db_path
        self._redactor = redactor or get_pii_redactor()
        self._logger = get_logger("inkflow.memory.vector_store")
        if db_path != ":memory:":
            Path(db_path).expanduser().parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS editorial_memories (
                memory_id TEXT PRIMARY KEY,
                app_name TEXT NOT NULL,
                user_id TEXT NOT NULL,
                category TEXT NOT NULL,
                summary TEXT NOT NULL,
                embedding_json TEXT NOT NULL,
                recorded_at TEXT NOT NULL
            )
            """
        )
        self._conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_memories_app_user
            ON editorial_memories (app_name, user_id)
            """
        )
        self._conn.commit()

    def store_memory_sync(
        self,
        *,
        app_name: str,
        user_id: str,
        text: str,
        category: str = "editorial_preference",
    ) -> dict[str, Any]:
        """Scrub PII from text and persist its vector embedding durably in SQLite."""
        redaction = self._redactor.redact_text(text.strip())
        scrubbed = redaction.redacted_text
        if not scrubbed:
            return {"stored": False, "reason": "empty_after_redaction"}

        memory_id = f"MEM-{uuid.uuid4().hex[:8].upper()}"
        embedding = _embed_text(scrubbed)
        recorded_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

        self._conn.execute(
            """
            INSERT INTO editorial_memories (
                memory_id, app_name, user_id, category, summary, embedding_json, recorded_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                memory_id,
                app_name,
                user_id,
                category,
                scrubbed,
                json.dumps(embedding),
                recorded_at,
            ),
        )
        self._conn.commit()
        self._logger.info(
            "memory_persisted",
            memory_id=memory_id,
            user_id=user_id,
            category=category,
            pii_redacted_count=redaction.redaction_count,
        )
        return {
            "stored": True,
            "memory_id": memory_id,
            "summary": scrubbed,
            "category": category,
            "recorded_at": recorded_at,
            "pii_redacted_count": redaction.redaction_count,
        }

    def query_memories_sync(
        self,
        *,
        app_name: str,
        user_id: str,
        query: str,
        top_k: int = 5,
    ) -> list[dict[str, Any]]:
        """Retrieve the top-k semantically similar editorial memories for a user."""
        query_vec = _embed_text(query)
        rows = self._conn.execute(
            """
            SELECT memory_id, category, summary, embedding_json, recorded_at
            FROM editorial_memories
            WHERE app_name = ? AND user_id = ?
            ORDER BY recorded_at DESC
            LIMIT 200
            """,
            (app_name, user_id),
        ).fetchall()

        scored: list[dict[str, Any]] = []
        query_terms = set(_TOKEN_RE.findall(query.lower()))
        for row in rows:
            emb = json.loads(row["embedding_json"])
            cos_sim = _cosine_similarity(query_vec, emb)
            summary_terms = set(_TOKEN_RE.findall(str(row["summary"]).lower()))
            lexical_bonus = (
                len(query_terms & summary_terms) / max(1, len(query_terms))
                if query_terms
                else 0.0
            )
            blended_score = round(min(1.0, 0.7 * cos_sim + 0.3 * lexical_bonus), 4)
            scored.append(
                {
                    "memory_id": row["memory_id"],
                    "summary": row["summary"],
                    "category": row["category"],
                    "similarity_score": blended_score,
                    "recorded_at": row["recorded_at"],
                }
            )

        scored.sort(key=lambda item: item["similarity_score"], reverse=True)
        return scored[:top_k]

    async def add_session_to_memory(self, session: Session) -> None:
        """Extract salient turns from an ADK ``Session``, scrub PII, and persist vectors."""
        app_name = getattr(session, "app_name", "inkflow")
        user_id = getattr(session, "user_id", "default_author")
        events = getattr(session, "events", []) or []

        extracted_snippets: list[str] = []
        for event in events:
            content = getattr(event, "content", None)
            parts = getattr(content, "parts", None) if content else None
            if not parts:
                continue
            for part in parts:
                text = getattr(part, "text", None)
                if text and len(text.strip()) >= 12:
                    extracted_snippets.append(text.strip()[:500])

        if not extracted_snippets:
            return

        consolidated = " | ".join(extracted_snippets[-6:])
        await asyncio.to_thread(
            self.store_memory_sync,
            app_name=app_name,
            user_id=user_id,
            text=consolidated,
            category="session_consolidation",
        )

    async def search_memory(
        self,
        *,
        app_name: str,
        user_id: str,
        query: str,
    ) -> SearchMemoryResponse:
        """Search persisted vector memories and return ADK ``SearchMemoryResponse``."""
        matches = await asyncio.to_thread(
            self.query_memories_sync,
            app_name=app_name,
            user_id=user_id,
            query=query,
            top_k=5,
        )
        entries = [
            MemoryEntry(
                content=types.Content(
                    role="user",
                    parts=[types.Part.from_text(text=item["summary"])],
                ),
                author=item["category"],
                timestamp=item["recorded_at"],
            )
            for item in matches
        ]
        return SearchMemoryResponse(memories=entries)

    def close(self) -> None:
        """Close the underlying SQLite connection cleanly."""
        self._conn.close()


_SHARED_LOCAL_MEMORY_SERVICE: PersistentVectorMemoryService | None = None


def build_memory_service(
    settings: InkFlowSettings | None = None,
) -> BaseMemoryService:
    """Return Vertex AI Memory Bank in production or SQLite PersistentVectorMemoryService locally."""
    global _SHARED_LOCAL_MEMORY_SERVICE
    cfg = settings or get_settings()
    logger = get_logger("inkflow.memory.factory")

    if cfg.agent_engine_id and cfg.google_cloud_project:
        logger.info(
            "memory_service_initialized",
            backend="vertex_ai_memory_bank",
            location=cfg.google_cloud_location,
            agent_engine_id=cfg.agent_engine_id,
        )
        return VertexAiMemoryBankService(
            project=cfg.google_cloud_project,
            location=cfg.google_cloud_location,
            agent_engine_id=cfg.agent_engine_id,
        )

    cfg.ensure_local_data_dirs()
    _SHARED_LOCAL_MEMORY_SERVICE = PersistentVectorMemoryService(db_path=cfg.memory_db_path)
    logger.info(
        "memory_service_initialized",
        backend="sqlite_persistent_vector_store",
        db_path=cfg.memory_db_path,
    )
    return _SHARED_LOCAL_MEMORY_SERVICE


def get_local_vector_memory_service() -> PersistentVectorMemoryService:
    """Return the active local ``PersistentVectorMemoryService`` for direct tool queries."""
    global _SHARED_LOCAL_MEMORY_SERVICE
    if _SHARED_LOCAL_MEMORY_SERVICE is None:
        cfg = get_settings()
        cfg.ensure_local_data_dirs()
        _SHARED_LOCAL_MEMORY_SERVICE = PersistentVectorMemoryService(db_path=cfg.memory_db_path)
    return _SHARED_LOCAL_MEMORY_SERVICE


def set_local_vector_memory_service(service: PersistentVectorMemoryService) -> None:
    """Override the local vector memory service (primarily for isolated tests)."""
    global _SHARED_LOCAL_MEMORY_SERVICE
    _SHARED_LOCAL_MEMORY_SERVICE = service
