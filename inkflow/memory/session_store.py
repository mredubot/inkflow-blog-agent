"""Persistent ADK session storage backed by SQLAlchemy (SQLite locally, Cloud SQL in prod)."""

from __future__ import annotations

from google.adk.sessions import DatabaseSessionService

from inkflow.config.settings import InkFlowSettings, get_settings
from inkflow.observability.logging import get_logger


def build_session_service(
    settings: InkFlowSettings | None = None,
) -> DatabaseSessionService:
    """Create an ADK ``DatabaseSessionService`` connected to a durable relational store.

    - Local development defaults to async SQLite (``sqlite+aiosqlite:///...``).
    - Production uses a Cloud SQL PostgreSQL connection URI injected securely
      from Google Cloud Secret Manager (``postgresql+asyncpg://...``).
    """
    cfg = settings or get_settings()
    cfg.ensure_local_data_dirs()

    logger = get_logger("inkflow.memory.session_store")
    backend_scheme = cfg.session_db_url.split(":", maxsplit=1)[0]
    logger.info(
        "session_service_initialized",
        backend_scheme=backend_scheme,
        environment=cfg.environment,
    )
    return DatabaseSessionService(db_url=cfg.session_db_url)
