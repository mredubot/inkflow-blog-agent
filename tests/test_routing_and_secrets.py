"""Tests for Strategic Model Routing, Secret Manager injection, and public repo hygiene."""

from __future__ import annotations

import re
from pathlib import Path
from types import SimpleNamespace

import pytest

from inkflow.config.model_router import ModelRouter, ModelTier, TaskComplexity
from inkflow.config.secrets import MaskedSecret, SecretManagerProvider, SecretResolutionError
from inkflow.config.settings import InkFlowSettings


def test_strategic_model_router_separates_flash_and_pro_workloads() -> None:
    """Fast lookups/dispatch use Flash; planning/drafting/critique use Pro."""
    settings = InkFlowSettings(
        fast_model="gemini-2.5-flash",
        reasoning_model="gemini-2.5-pro",
    )
    router = ModelRouter(settings)

    triage = router.route(TaskComplexity.COORDINATOR_TRIAGE)
    research = router.route(TaskComplexity.TOPIC_RESEARCH)
    compaction = router.route(TaskComplexity.HISTORY_COMPACTION)
    assert triage.tier == ModelTier.FAST_FLASH
    assert triage.model_name == "gemini-2.5-flash"
    assert research.tier == ModelTier.FAST_FLASH
    assert compaction.tier == ModelTier.FAST_FLASH

    outline = router.route(TaskComplexity.OUTLINE_ARCHITECTURE)
    drafting = router.route(TaskComplexity.LONG_FORM_DRAFTING)
    critique = router.route(TaskComplexity.EDITORIAL_CRITIQUE)
    assert outline.tier == ModelTier.DEEP_PRO
    assert outline.model_name == "gemini-2.5-pro"
    assert drafting.tier == ModelTier.DEEP_PRO
    assert critique.tier == ModelTier.DEEP_PRO

    # Long-context escalation automatically promotes Flash tasks to Pro
    escalated = router.route(TaskComplexity.TOPIC_RESEARCH, estimated_input_tokens=15000)
    assert escalated.tier == ModelTier.DEEP_PRO


def test_secret_manager_provider_resolves_and_masks_secrets() -> None:
    """SecretManagerProvider fetches from GCP Secret Manager and hides raw values in repr/str."""
    requested_names: list[str] = []

    class FakeSecretManagerClient:
        def access_secret_version(self, *, request: dict[str, str]):
            requested_names.append(request["name"])
            return SimpleNamespace(
                payload=SimpleNamespace(data=b"synthetic-secret-value-for-unit-test")
            )

    provider = SecretManagerProvider(
        project_id="sandbox-demo-proj",
        backend="gcp_secret_manager",
        client=FakeSecretManagerClient(),
    )
    secret = provider.get_secret(
        secret_id="inkflow-cms-api-token",
        env_var="INKFLOW_CMS_API_TOKEN",
        required=True,
    )
    assert isinstance(secret, MaskedSecret)
    assert requested_names == [
        "projects/sandbox-demo-proj/secrets/inkflow-cms-api-token/versions/latest"
    ]
    assert secret.get_secret_value() == "synthetic-secret-value-for-unit-test"
    assert "synthetic-secret-value-for-unit-test" not in repr(secret)
    assert "synthetic-secret-value-for-unit-test" not in str(secret)

    # Required missing secret in env mode raises clear SecretResolutionError
    env_provider = SecretManagerProvider(backend="env")
    with pytest.raises(SecretResolutionError):
        env_provider.get_secret(
            secret_id="missing-secret",
            env_var="INKFLOW_DEFINITELY_UNSET_SECRET_999",
            required=True,
        )


def test_repository_contains_no_hardcoded_keys_or_raw_print_calls() -> None:
    """Static security hygiene check verifying zero hardcoded secrets and structured logging."""
    repo_root = Path(__file__).resolve().parent.parent
    forbidden_patterns = (
        re.compile(r"AIza[0-9A-Za-z\-_]{20,}"),
        re.compile(r"\b(?:sk|ghp|gho)-[0-9A-Za-z_\-]{16,}\b"),
        re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    )
    raw_print_re = re.compile(r"(?m)^\s*print\(")

    for py_file in (repo_root / "inkflow").rglob("*.py"):
        content = py_file.read_text(encoding="utf-8")
        assert not raw_print_re.search(content), f"Found raw print() in {py_file}"
        for pattern in forbidden_patterns:
            assert not pattern.search(content), f"Forbidden pattern {pattern} found in {py_file}"
