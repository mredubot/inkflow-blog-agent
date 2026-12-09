"""Tests for Category 3: ADK Multi-Agent Topology, App Compaction/Caching, and HITL Wiring."""

from __future__ import annotations

from google.adk.agents import LoopAgent, ParallelAgent, SequentialAgent
from google.adk.tools import FunctionTool

from inkflow.agent import build_inkflow_app
from inkflow.config.settings import InkFlowSettings
from inkflow.schemas.models import ArticleOutline, BlogDraftArtifact


def _walk_agents(agent) -> list:
    nodes = [agent]
    for sub in getattr(agent, "sub_agents", []) or []:
        nodes.extend(_walk_agents(sub))
    return nodes


def test_adk_app_wires_multi_agent_patterns_routing_compaction_and_plugins(tmp_path) -> None:
    """Verify full ADK App structure: unique names, Flash/Pro split, schemas, HITL, compaction."""
    settings = InkFlowSettings(
        fast_model="gemini-2.5-flash",
        reasoning_model="gemini-2.5-pro",
        session_db_url=f"sqlite+aiosqlite:///{tmp_path}/sessions.db",
        memory_db_path=str(tmp_path / "memory.db"),
    )
    adk_app, memory_plugin = build_inkflow_app(settings)

    assert adk_app.name == "inkflow"
    assert memory_plugin in adk_app.plugins
    assert len(adk_app.plugins) == 3
    assert adk_app.events_compaction_config is not None
    assert adk_app.context_cache_config is not None
    assert adk_app.resumability_config is not None
    assert adk_app.resumability_config.is_resumable is True

    all_agents = _walk_agents(adk_app.root_agent)
    names = [a.name for a in all_agents]
    # ADK requires globally unique agent names across the tree
    assert len(names) == len(set(names)), f"Duplicate agent names found: {names}"

    by_name = {a.name: a for a in all_agents}
    assert isinstance(by_name["blog_production_pipeline"], SequentialAgent)
    assert isinstance(by_name["research_and_guidelines_stage"], ParallelAgent)
    assert isinstance(by_name["editorial_refinement_loop"], LoopAgent)

    # Verify Flash vs Pro Strategic Model Routing
    assert by_name["inkflow_coordinator"].model == "gemini-2.5-flash"
    assert by_name["topic_researcher_agent"].model == "gemini-2.5-flash"
    assert by_name["brand_strategist_agent"].model == "gemini-2.5-flash"
    assert by_name["publishing_specialist_agent"].model == "gemini-2.5-flash"

    assert by_name["outline_architect_agent"].model == "gemini-2.5-pro"
    assert by_name["technical_writer_agent"].model == "gemini-2.5-pro"
    assert by_name["editorial_critic_agent"].model == "gemini-2.5-pro"
    assert by_name["draft_reviser_agent"].model == "gemini-2.5-pro"

    # Verify strict output_schema agents do not mix tools (ADK best practice)
    assert by_name["outline_architect_agent"].output_schema is ArticleOutline
    assert not (getattr(by_name["outline_architect_agent"], "tools", None) or [])
    assert by_name["technical_writer_agent"].output_schema is BlogDraftArtifact
    assert not (getattr(by_name["technical_writer_agent"], "tools", None) or [])

    # Verify publishing specialist wraps high-stakes tools in FunctionTool with confirmation
    pub_tools = by_name["publishing_specialist_agent"].tools
    function_tools = [t for t in pub_tools if isinstance(t, FunctionTool)]
    assert len(function_tools) == 2
