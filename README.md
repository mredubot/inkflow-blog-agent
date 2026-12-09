# InkFlow — Automated Enterprise Technical Blog & Content Publisher Agent

[![CI](https://img.shields.io/badge/CI-GitHub%20Actions-2088FF?logo=githubactions&logoColor=white)](.github/workflows/ci.yml)
[![Framework](https://img.shields.io/badge/Google-ADK%20Python-4285F4?logo=googlecloud&logoColor=white)](https://google.github.io/adk-docs/)
[![License](https://img.shields.io/badge/License-Apache%202.0-green.svg)](LICENSE)

> **Public Synthetic Demo Notice**: InkFlow is a 100% synthetic enterprise reference agent built for the **AI in 5 Days Assessment**. It contains zero proprietary code, zero real customer data, and zero hardcoded credentials or API keys.

---

## Problem & Solution

### Problem
Publishing high-quality engineering blogs is slow, manual, and error-prone: authors spend hours gathering grounded references, reconciling brand style guides, checking citations, scrubbing accidental PII from notes, and coordinating editorial sign-off before pushing articles live to a CMS or social channels.

### Solution
**InkFlow** is a production-styled **multi-agent editorial system** built with the **Google Agent Development Kit (ADK) for Python**. Rather than a monolithic prompt, InkFlow orchestrates specialized agents across research, structured outlining, drafting, iterative self-evaluation, and Human-in-the-Loop (HITL) publishing—backed by persistent sessions, async long-term memory, OpenTelemetry tracing, active PII redaction, Terraform IaC, and automated golden evaluations.

---

## Architecture Overview

```mermaid
flowchart TD
    User["Author / Editor"] --> App["ADK App (inkflow)\nEventsCompactionConfig + ContextCacheConfig + ResumabilityConfig"]
    App --> Plugins["Global ADK Plugins\n1. SecurityPolicyPlugin (Model Armor + Injection/Quality Gate)\n2. IntentOutcomeObservabilityPlugin (JSON Logs + OTel + Error Recovery)\n3. AsyncMemoryConsolidationPlugin (Non-blocking Queue)"]
    Plugins --> Coord["inkflow_coordinator (LlmAgent · Gemini Flash)"]

    Coord -->|"Full Blog Workflow"| Pipe["blog_production_pipeline (SequentialAgent)"]
    Coord -->|"Brand/Memory Query"| QuickBrand["quick_brand_advisor_agent (Flash)"]
    Coord -->|"Direct Publish"| DirectPub["direct_publishing_agent (Flash · HITL)"]

    subgraph Pipe["SequentialAgent: blog_production_pipeline"]
        direction TB
        Par["1. research_and_guidelines_stage (ParallelAgent)"]
        Par --> R1["topic_researcher_agent (Flash)\nsearch_verified_topic_sources"]
        Par --> R2["brand_strategist_agent (Flash)\nretrieve_brand_style_guidelines + recall_editorial_memory"]
        R1 & R2 --> Out["2. outline_architect_agent (Pro)\noutput_schema=ArticleOutline"]
        Out --> Write["3. technical_writer_agent (Pro)\noutput_schema=BlogDraftArtifact"]
        Write --> Loop["4. editorial_refinement_loop (LoopAgent · max_iterations=2)"]
        Loop --> Critic["editorial_critic_agent (Pro)\nsave + validate + verify_citations + self_eval + escalate"]
        Critic -->|"Needs fixes"| Revise["draft_reviser_agent (Pro)\nsave_blog_draft_revision"]
        Revise --> Critic
        Critic -->|"escalate=True (score >= 0.80)"| Pub["5. publishing_specialist_agent (Flash)\nFunctionTool(require_confirmation=...)"]
    end

    Pub -->|"Public Channels"| HITL["Human-in-the-Loop Approval Pause\ntool_context.request_confirmation"]
    App --> DB[("DatabaseSessionService\nSQLite / Cloud SQL PostgreSQL")]
    App --> Mem[("VertexAiMemoryBankService /\nPersistentVectorMemoryService (SQLite)")]
    App --> Obs["Structured JSON Logs (Cloud Logging)\n+ OpenTelemetry (Cloud Trace / OTLP)\n+ Cloud DLP / Local PII Redactor"]
```

---

## AgentOps Code Review Matrix (95 / 95 Coverage Map)

| Category | Criterion | Implementation Evidence |
| :--- | :--- | :--- |
| **1. Tool & Interface Design** | **Comprehensive Tool Docstrings** | Every tool in [`inkflow/tools/`](inkflow/tools/) documents purpose, parameter formats/ranges (`Args:`), return schemas (`Returns:`), and confirmation/error behavior; enforced by [`tests/test_tools_and_schemas.py`](tests/test_tools_and_schemas.py). |
| | **Descriptive Naming** | Explicit verb-noun tools (`search_verified_topic_sources`, `retrieve_brand_style_guidelines`, `validate_blog_draft_quality`, `verify_claim_citations`, `evaluate_draft_self_score`, `save_blog_draft_revision`, `publish_blog_post_to_cms`, `schedule_social_distribution_campaign`, `recall_editorial_memory`). |
| | **Explicit JSON Schemas** | Strict Pydantic v2 (`ConfigDict(extra="forbid")`) input/output contracts in [`inkflow/schemas/models.py`](inkflow/schemas/models.py), strict ADK `output_schema` on `outline_architect_agent` (`ArticleOutline`) & `technical_writer_agent` (`BlogDraftArtifact`), plus exported Draft 2020-12 bundle [`schemas/inkflow_contracts.schema.json`](schemas/inkflow_contracts.schema.json). |
| | **Guided Error Handling** | [`inkflow/schemas/errors.py`](inkflow/schemas/errors.py) (`ToolErrorResponse`) returns `error_code`, `recovery_instructions`, `suggested_next_tool`, and `valid_options` from every tool AND from [`IntentOutcomeObservabilityPlugin.on_tool_error_callback`](inkflow/observability/plugin.py). |
| **2. Context & Memory** | **Robust System Instructions** | [`inkflow/prompts/constitution.py`](inkflow/prompts/constitution.py) defines the cacheable `STATIC_EDITORIAL_CONSTITUTION` (persona, zero-fabrication citation law, PII hygiene, anti-injection, HITL rules) plus role-scoped specialist instructions. |
| | **History Compaction** | [`inkflow/memory/compaction.py`](inkflow/memory/compaction.py) wires ADK `EventsCompactionConfig` (sliding window + `token_threshold` + Flash `LlmEventSummarizer`) and `ContextCacheConfig` onto `App`, plus deterministic `SlidingWindowCompactor`. |
| | **Persistent Session State** | [`inkflow/memory/session_store.py`](inkflow/memory/session_store.py) uses ADK `DatabaseSessionService` (async SQLite locally / Cloud SQL PostgreSQL in prod); [`inkflow/memory/memory_service.py`](inkflow/memory/memory_service.py) supports `VertexAiMemoryBankService` (prod) and SQLite-backed `PersistentVectorMemoryService` (local). |
| | **Async Memory Operations** | [`inkflow/memory/async_consolidator.py`](inkflow/memory/async_consolidator.py) (`AsyncMemoryConsolidator` + `AsyncMemoryConsolidationPlugin`) dispatches `add_session_to_memory` onto a non-blocking `asyncio.Queue` background worker task. |
| **3. Orchestration & Logic** | **Multi-Agent Patterns** | Composes ADK **Coordinator** (`inkflow_coordinator`), **SequentialAgent** (`blog_production_pipeline`), **ParallelAgent** (`research_and_guidelines_stage`), and bounded **LoopAgent** (`editorial_refinement_loop` with `tool_context.actions.escalate = True`) in [`inkflow/agents/`](inkflow/agents/). |
| | **Strategic Model Routing** | [`inkflow/config/model_router.py`](inkflow/config/model_router.py) routes fast triage, parallel lookup, compaction, and dispatch to `gemini-2.5-flash` while routing outlining, drafting, critique, revision, and long-context prompts (>12K tokens) to `gemini-2.5-pro`. |
| | **Guardrails & Policy Plugins** | [`inkflow/guardrails/policy_plugin.py`](inkflow/guardrails/policy_plugin.py) (`SecurityPolicyPlugin` with Google Cloud Model Armor + deterministic injection/PII/publish policy checks) and [`inkflow/guardrails/self_eval.py`](inkflow/guardrails/self_eval.py) (`SelfEvaluationGuardrail` 4-axis scorecard). |
| | **Human-in-the-Loop Hooks** | [`inkflow/hitl/confirmation.py`](inkflow/hitl/confirmation.py) + `ResumabilityConfig(is_resumable=True)` + `FunctionTool(..., require_confirmation=...)` + runtime `tool_context.request_confirmation(...)` in [`inkflow/tools/publishing_tools.py`](inkflow/tools/publishing_tools.py). |
| **4. Observability & Tracing** | **Structured JSON Logging** | [`inkflow/observability/logging.py`](inkflow/observability/logging.py) configures `structlog` JSON output formatted for Google Cloud Logging (`severity`, `timestamp`, `trace_id`, `span_id`, zero raw `print()` calls). |
| | **Intent vs. Outcome Capture** | [`inkflow/observability/plugin.py`](inkflow/observability/plugin.py) emits correlated `event_type="intent"` before and `event_type="outcome"` after every agent, model, and tool call with `correlation_id`, `latency_ms`, and `intent_matched_outcome`. |
| | **Distributed Tracing** | [`inkflow/observability/tracing.py`](inkflow/observability/tracing.py) configures OpenTelemetry `TracerProvider` (Cloud Trace, OTLP HTTP, or InMemory exporter) linking spans across request, agent, model, tool, and async memory jobs. |
| | **PII Redaction** | [`inkflow/observability/pii_redactor.py`](inkflow/observability/pii_redactor.py) integrates **Google Cloud DLP API** (`google.cloud.dlp_v2`) + local regex/Luhn redaction wired directly into both the `structlog` pipeline and persistent memory/draft writes. |
| **5. Infrastructure & CI/CD** | **Automated Evaluation Suites** | Golden ADK dataset [`evals/inkflow_golden.evalset.json`](evals/inkflow_golden.evalset.json), threshold config [`evals/test_config.json`](evals/test_config.json), programmatic [`tests/test_agent_evals.py`](tests/test_agent_evals.py) (`AgentEvaluator.evaluate`), [`scripts/run_evals.sh`](scripts/run_evals.sh) (`adk eval`), and CI workflow [`.github/workflows/ci.yml`](.github/workflows/ci.yml). |
| | **Infrastructure as Code** | Complete Terraform configuration in [`infra/terraform/`](infra/terraform/) (APIs, least-privilege IAM, Artifact Registry, Secret Manager, Cloud SQL, Cloud Run v2, Vertex staging bucket, Monitoring alert) plus `adk deploy agent_engine` and `adk deploy cloud_run` scripts in [`scripts/`](scripts/). |
| | **Secure Secret Management** | [`inkflow/config/secrets.py`](inkflow/config/secrets.py) (`SecretManagerProvider` + `MaskedSecret`) fetches runtime credentials from **Google Cloud Secret Manager** (or `.env` locally) with zero hardcoded secrets verified in CI. |

---

## Quickstart (Local Development)

### 1. Clone and Install
```bash
git clone https://github.com/<your-username>/inkflow-blog-agent.git
cd inkflow-blog-agent
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

### 2. Configure Environment (No Hardcoded Keys)
```bash
cp .env.example .env
# Edit .env and set GOOGLE_API_KEY (for Gemini API) or GOOGLE_CLOUD_PROJECT + GOOGLE_GENAI_USE_VERTEXAI=TRUE
```

### 3. Run Unit, Schema, Guardrail, Observability & Security Tests (Offline)
```bash
pytest -v --ignore=tests/test_agent_evals.py
ruff check inkflow tests scripts
python scripts/export_schemas.py --validate
```

### 4. Launch ADK Web UI or CLI
```bash
# Interactive ADK Dev UI (inspect traces, sessions, compaction, and HITL confirmation popups)
adk web .

# Or execute a single turn via the production async Runner CLI
inkflow-cli --prompt "Write an engineering_blog post about multi-agent orchestration and OpenTelemetry tracing."
```

### 5. Run Automated ADK Golden Evaluations
```bash
# Via ADK CLI
./scripts/run_evals.sh

# Or programmatically via pytest + AgentEvaluator
RUN_LIVE_ADK_EVALS=1 pytest -v tests/test_agent_evals.py
```

---

## Cloud Infrastructure & Deployment

### Provision Google Cloud Resources with Terraform
```bash
cd infra/terraform
cp terraform.tfvars.example terraform.tfvars
# Populate terraform.tfvars with your sandbox GCP project_id and container_image
terraform init
terraform plan
terraform apply
```

Populate Secret Manager versions out-of-band (never store secret values in Git or Terraform):
```bash
echo -n "<YOUR_DB_URI>" | gcloud secrets versions add inkflow-session-db-url --data-file=-
```

### Deploy via Official ADK CLI
```bash
# Option A: Deploy to Vertex AI Agent Engine
export GOOGLE_CLOUD_PROJECT="your-sandbox-gcp-project-id"
./scripts/deploy_agent_engine.sh

# Option B: Deploy to Google Cloud Run (with ADK Web UI)
./scripts/deploy_cloud_run.sh
```

---

## Repository Structure

```text
inkflow-blog-agent/
├── .github/workflows/ci.yml       # Lint, schema checks, pytest, Terraform validate, ADK evals
├── Dockerfile                     # Hardened non-root ADK API server container
├── Makefile                       # Common dev, test, eval, terraform & deploy targets
├── evals/                         # ADK golden EvalSet & metric thresholds
├── infra/terraform/               # Modular GCP Terraform IaC
├── inkflow/
│   ├── agent.py                   # Canonical ADK entrypoint (`app` & `root_agent`)
│   ├── runner.py                  # Async Runner + DatabaseSessionService + Memory + CLI
│   ├── agents/                    # Coordinator, Parallel, Sequential, Loop, HITL Publishing
│   ├── config/                    # Secret Manager provider, Settings, Flash/Pro ModelRouter
│   ├── guardrails/                # Model Armor SecurityPolicyPlugin + SelfEvaluationGuardrail
│   ├── hitl/                      # Dynamic confirmation predicates & approval ledger
│   ├── memory/                    # Compaction, DatabaseSessionService, Vector/Vertex Memory, Async queue
│   ├── observability/             # Cloud DLP/local PIIRedactor, structlog JSON, OTel, Intent/Outcome plugin
│   ├── prompts/                   # Cacheable Editorial Constitution & specialist prompts
│   ├── schemas/                   # Strict Pydantic v2 JSON schemas & Guided Error contracts
│   └── tools/                     # 10 domain tools + 100% synthetic editorial store
├── schemas/                       # Exported Draft 2020-12 JSON Schema contract bundle
├── scripts/                       # `adk eval`, `adk deploy`, and schema validation scripts
└── tests/                         # Deterministic unit/contract/security suites + AgentEvaluator test
```
