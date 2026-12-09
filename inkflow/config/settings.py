"""Typed runtime settings for InkFlow Blog Agent."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from inkflow.config.secrets import MaskedSecret, SecretManagerProvider


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None:
        return default
    return int(raw.strip())


def _env_float(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None:
        return default
    return float(raw.strip())


@dataclass(frozen=True)
class InkFlowSettings:
    """Centralized, 12-factor configuration for the InkFlow ADK application."""

    environment: str = "local"
    service_name: str = "inkflow-blog-agent"
    service_version: str = "1.0.0"
    log_level: str = "INFO"

    # Google Cloud / Vertex AI
    google_cloud_project: str | None = None
    google_cloud_location: str = "us-central1"
    use_vertex_ai: bool = False

    # Strategic Model Routing defaults
    fast_model: str = "gemini-2.5-flash"
    reasoning_model: str = "gemini-2.5-pro"

    # Secret Manager configuration
    secret_backend: str = "env"
    api_key_secret_id: str = "inkflow-gemini-api-key"
    db_url_secret_id: str = "inkflow-session-db-url"
    cms_token_secret_id: str = "inkflow-cms-api-token"
    social_token_secret_id: str = "inkflow-social-api-token"

    # Persistent Session & Long-Term Memory
    session_db_url: str = "sqlite+aiosqlite:///./.inkflow_data/sessions.db"
    memory_db_path: str = "./.inkflow_data/editorial_memory.db"
    agent_engine_id: str | None = None

    # Context Compaction & Caching
    compaction_interval: int = 4
    compaction_overlap: int = 1
    compaction_token_threshold: int = 16000
    context_cache_min_tokens: int = 2048
    context_cache_ttl_seconds: int = 1800
    context_cache_intervals: int = 10

    # Security, Guardrails & PII Redaction
    enable_cloud_dlp: bool = False
    model_armor_prompt_template: str | None = None
    model_armor_response_template: str | None = None
    min_quality_score: float = 0.80

    # Observability
    otlp_endpoint: str | None = None
    enable_cloud_trace: bool = False

    # Secret provider (not compared in equality checks)
    secret_provider: SecretManagerProvider = field(
        default_factory=lambda: SecretManagerProvider(backend="env"),
        repr=False,
        compare=False,
    )

    @classmethod
    def from_env(
        cls, secret_provider: SecretManagerProvider | None = None
    ) -> InkFlowSettings:
        """Load settings from environment variables and Secret Manager."""
        project_id = os.getenv("GOOGLE_CLOUD_PROJECT") or None
        secret_backend = os.getenv("INKFLOW_SECRET_BACKEND", "env")
        provider = secret_provider or SecretManagerProvider(
            project_id=project_id,
            backend=secret_backend,
        )

        db_url_secret = provider.get_secret(
            secret_id=os.getenv("INKFLOW_DB_URL_SECRET_ID", "inkflow-session-db-url"),
            env_var="INKFLOW_SESSION_DB_URL",
            default="sqlite+aiosqlite:///./.inkflow_data/sessions.db",
        )
        resolved_db_url = (
            db_url_secret.get_secret_value()
            if db_url_secret is not None
            else "sqlite+aiosqlite:///./.inkflow_data/sessions.db"
        )

        return cls(
            environment=os.getenv("INKFLOW_ENV", "local"),
            service_name=os.getenv("INKFLOW_SERVICE_NAME", "inkflow-blog-agent"),
            service_version=os.getenv("INKFLOW_SERVICE_VERSION", "1.0.0"),
            log_level=os.getenv("INKFLOW_LOG_LEVEL", "INFO").upper(),
            google_cloud_project=project_id,
            google_cloud_location=os.getenv("GOOGLE_CLOUD_LOCATION", "us-central1"),
            use_vertex_ai=_env_bool("GOOGLE_GENAI_USE_VERTEXAI", default=False),
            fast_model=os.getenv("INKFLOW_FAST_MODEL", "gemini-2.5-flash"),
            reasoning_model=os.getenv("INKFLOW_REASONING_MODEL", "gemini-2.5-pro"),
            secret_backend=secret_backend,
            api_key_secret_id=os.getenv("INKFLOW_API_KEY_SECRET_ID", "inkflow-gemini-api-key"),
            db_url_secret_id=os.getenv("INKFLOW_DB_URL_SECRET_ID", "inkflow-session-db-url"),
            cms_token_secret_id=os.getenv("INKFLOW_CMS_TOKEN_SECRET_ID", "inkflow-cms-api-token"),
            social_token_secret_id=os.getenv(
                "INKFLOW_SOCIAL_TOKEN_SECRET_ID", "inkflow-social-api-token"
            ),
            session_db_url=resolved_db_url,
            memory_db_path=os.getenv(
                "INKFLOW_MEMORY_DB_PATH", "./.inkflow_data/editorial_memory.db"
            ),
            agent_engine_id=os.getenv("INKFLOW_AGENT_ENGINE_ID") or None,
            compaction_interval=_env_int("INKFLOW_COMPACTION_INTERVAL", 4),
            compaction_overlap=_env_int("INKFLOW_COMPACTION_OVERLAP", 1),
            compaction_token_threshold=_env_int("INKFLOW_COMPACTION_TOKEN_THRESHOLD", 16000),
            context_cache_min_tokens=_env_int("INKFLOW_CONTEXT_CACHE_MIN_TOKENS", 2048),
            context_cache_ttl_seconds=_env_int("INKFLOW_CONTEXT_CACHE_TTL_SECONDS", 1800),
            context_cache_intervals=_env_int("INKFLOW_CONTEXT_CACHE_INTERVALS", 10),
            enable_cloud_dlp=_env_bool("INKFLOW_ENABLE_CLOUD_DLP", default=False),
            model_armor_prompt_template=os.getenv("INKFLOW_MODEL_ARMOR_PROMPT_TEMPLATE") or None,
            model_armor_response_template=(
                os.getenv("INKFLOW_MODEL_ARMOR_RESPONSE_TEMPLATE") or None
            ),
            min_quality_score=_env_float("INKFLOW_MIN_QUALITY_SCORE", 0.80),
            otlp_endpoint=os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT") or None,
            enable_cloud_trace=_env_bool("INKFLOW_ENABLE_CLOUD_TRACE", default=False),
            secret_provider=provider,
        )

    def resolve_cms_token(self) -> MaskedSecret | None:
        """Resolve the CMS publishing API token from Secret Manager or env."""
        return self.secret_provider.get_secret(
            secret_id=self.cms_token_secret_id,
            env_var="INKFLOW_CMS_API_TOKEN",
        )

    def resolve_social_token(self) -> MaskedSecret | None:
        """Resolve the social distribution API token from Secret Manager or env."""
        return self.secret_provider.get_secret(
            secret_id=self.social_token_secret_id,
            env_var="INKFLOW_SOCIAL_API_TOKEN",
        )

    def ensure_local_data_dirs(self) -> None:
        """Create parent directories for local SQLite databases when using local paths."""
        if self.session_db_url.startswith("sqlite"):
            raw_path = self.session_db_url.split(":///", maxsplit=1)[-1]
            if raw_path and raw_path != ":memory:":
                Path(raw_path).expanduser().parent.mkdir(parents=True, exist_ok=True)
        if self.memory_db_path and self.memory_db_path != ":memory:":
            Path(self.memory_db_path).expanduser().parent.mkdir(parents=True, exist_ok=True)


@lru_cache(maxsize=1)
def get_settings() -> InkFlowSettings:
    """Return the cached singleton ``InkFlowSettings`` instance."""
    return InkFlowSettings.from_env()
