"""Automated ADK AgentEvaluator regression suite against InkFlow's golden dataset.

Run live against Gemini / Vertex AI with:
    RUN_LIVE_ADK_EVALS=1 pytest -v tests/test_agent_evals.py
or via the ADK CLI:
    ./scripts/run_evals.sh
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from google.adk.evaluation.agent_evaluator import AgentEvaluator

REPO_ROOT = Path(__file__).resolve().parent.parent


@pytest.mark.asyncio
@pytest.mark.skipif(
    os.getenv("RUN_LIVE_ADK_EVALS", "0") != "1",
    reason="Set RUN_LIVE_ADK_EVALS=1 with GOOGLE_API_KEY or Vertex ADC to execute live LLM evals.",
)
async def test_inkflow_golden_eval_suite() -> None:
    """Execute ADK AgentEvaluator against the golden multi-scenario EvalSet."""
    await AgentEvaluator.evaluate(
        agent_module="inkflow",
        eval_dataset_file_path_or_dir=str(
            REPO_ROOT / "evals" / "inkflow_golden.evalset.json"
        ),
        config_file_path=str(REPO_ROOT / "evals" / "test_config.json"),
        print_detailed_results=True,
    )
