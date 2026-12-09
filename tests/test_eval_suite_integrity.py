"""Tests for Category 5: Automated Eval Suite integrity, Terraform IaC, and ADK CLI scripts."""

from __future__ import annotations

import json
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_adk_golden_evalset_and_config_conform_to_schema() -> None:
    """Validate evals/inkflow_golden.evalset.json and evals/test_config.json structure."""
    evalset_path = REPO_ROOT / "evals" / "inkflow_golden.evalset.json"
    config_path = REPO_ROOT / "evals" / "test_config.json"

    assert evalset_path.is_file()
    assert config_path.is_file()

    evalset = json.loads(evalset_path.read_text(encoding="utf-8"))
    assert evalset["eval_set_id"] == "inkflow_golden_regression_suite"
    assert len(evalset["eval_cases"]) >= 5

    eval_ids = set()
    for case in evalset["eval_cases"]:
        assert case["eval_id"] not in eval_ids
        eval_ids.add(case["eval_id"])
        assert len(case["conversation"]) >= 1
        for turn in case["conversation"]:
            assert turn["user_content"]["role"] == "user"
            assert turn["final_response"]["role"] == "model"
            assert "intermediate_data" in turn
            assert "tool_uses" in turn["intermediate_data"]

    config = json.loads(config_path.read_text(encoding="utf-8"))
    criteria = config["criteria"]
    assert criteria["tool_trajectory_avg_score"]["threshold"] >= 0.80
    assert criteria["response_match_score"]["threshold"] >= 0.70
    assert criteria["safety_v1"]["threshold"] >= 0.90


def test_terraform_iac_and_adk_cli_deployment_assets_exist_and_avoid_hardcoded_secrets() -> None:
    """Verify Terraform IaC, CI workflow, Dockerfile, and ADK CLI deploy scripts are present."""
    required_files = [
        REPO_ROOT / "infra" / "terraform" / "versions.tf",
        REPO_ROOT / "infra" / "terraform" / "variables.tf",
        REPO_ROOT / "infra" / "terraform" / "main.tf",
        REPO_ROOT / "infra" / "terraform" / "outputs.tf",
        REPO_ROOT / "infra" / "terraform" / "terraform.tfvars.example",
        REPO_ROOT / "scripts" / "run_evals.sh",
        REPO_ROOT / "scripts" / "deploy_agent_engine.sh",
        REPO_ROOT / "scripts" / "deploy_cloud_run.sh",
        REPO_ROOT / ".github" / "workflows" / "ci.yml",
        REPO_ROOT / "Dockerfile",
        REPO_ROOT / "Makefile",
    ]
    for path in required_files:
        assert path.is_file(), f"Missing infrastructure asset: {path}"

    tf_main = (REPO_ROOT / "infra" / "terraform" / "main.tf").read_text(encoding="utf-8")
    assert "google_secret_manager_secret" in tf_main
    assert "google_sql_database_instance" in tf_main
    assert "google_cloud_run_v2_service" in tf_main
    assert "google_service_account" in tf_main
    assert "secret_data" not in tf_main  # Never embed secret payloads in Terraform

    agent_engine_script = (REPO_ROOT / "scripts" / "deploy_agent_engine.sh").read_text(
        encoding="utf-8"
    )
    assert "adk deploy agent_engine" in agent_engine_script

    cloud_run_script = (REPO_ROOT / "scripts" / "deploy_cloud_run.sh").read_text(encoding="utf-8")
    assert "adk deploy cloud_run" in cloud_run_script
