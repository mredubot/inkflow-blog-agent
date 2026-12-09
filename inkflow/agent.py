"""Canonical ADK application entrypoint exposing ``root_agent`` and ``app``.

Discovered automatically by ``adk web .``, ``adk api_server .``, ``adk eval inkflow ...``,
``adk deploy cloud_run inkflow``, and ``adk deploy agent_engine inkflow``.
"""

from __future__ import annotations

from google.adk.apps import App, ResumabilityConfig

from inkflow.agents.coordinator import build_root_coordinator
from inkflow.config.model_router import ModelRouter
from inkflow.config.settings import InkFlowSettings, get_settings
from inkflow.guardrails.policy_plugin import SecurityPolicyPlugin
from inkflow.memory.async_consolidator import AsyncMemoryConsolidationPlugin
from inkflow.memory.compaction import (
    build_context_cache_config,
    build_events_compaction_config,
)
from inkflow.observability.logging import configure_structured_logging
from inkflow.observability.pii_redactor import PIIRedactor
from inkflow.observability.plugin import IntentOutcomeObservabilityPlugin
from inkflow.observability.tracing import configure_tracing


def build_inkflow_app(
    settings: InkFlowSettings | None = None,
) -> tuple[App, AsyncMemoryConsolidationPlugin]:
    """Construct the fully wired InkFlow ADK ``App`` with plugins, compaction, and HITL.

    Returns:
        Tuple of ``(app, async_memory_plugin)`` so callers creating a ``Runner`` can
        attach a live ``AsyncMemoryConsolidator`` worker to the memory plugin.
    """
    cfg = settings or get_settings()

    redactor = PIIRedactor(
        project_id=cfg.google_cloud_project,
        enable_cloud_dlp=cfg.enable_cloud_dlp,
    )
    configure_tracing(
        service_name=cfg.service_name,
        service_version=cfg.service_version,
        environment=cfg.environment,
        google_cloud_project=cfg.google_cloud_project,
        enable_cloud_trace=cfg.enable_cloud_trace,
        otlp_endpoint=cfg.otlp_endpoint,
    )
    configure_structured_logging(
        log_level=cfg.log_level,
        service_name=cfg.service_name,
        project_id=cfg.google_cloud_project,
        redactor=redactor,
    )

    router = ModelRouter(cfg)
    coordinator = build_root_coordinator(router)

    security_plugin = SecurityPolicyPlugin(
        prompt_template_name=cfg.model_armor_prompt_template,
        response_template_name=cfg.model_armor_response_template,
        min_quality_score=cfg.min_quality_score,
        redactor=redactor,
    )
    observability_plugin = IntentOutcomeObservabilityPlugin(redactor=redactor)
    async_memory_plugin = AsyncMemoryConsolidationPlugin(
        root_agent_name=coordinator.name,
    )

    adk_app = App(
        name="inkflow",
        root_agent=coordinator,
        plugins=[
            security_plugin,
            observability_plugin,
            async_memory_plugin,
        ],
        events_compaction_config=build_events_compaction_config(cfg, router),
        context_cache_config=build_context_cache_config(cfg),
        resumability_config=ResumabilityConfig(is_resumable=True),
    )
    return adk_app, async_memory_plugin


app, _async_memory_plugin = build_inkflow_app()
root_agent = app.root_agent

__all__ = ["app", "build_inkflow_app", "root_agent"]
