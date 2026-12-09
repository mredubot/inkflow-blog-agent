.PHONY: install lint test evals schemas web deploy-cloud-run deploy-agent-engine tf-validate

install:
	pip install -e ".[dev]"

lint:
	ruff check inkflow tests scripts

test:
	pytest -v

evals:
	./scripts/run_evals.sh

schemas:
	python3 scripts/export_schemas.py

web:
	adk web .

deploy-cloud-run:
	./scripts/deploy_cloud_run.sh

deploy-agent-engine:
	./scripts/deploy_agent_engine.sh

tf-validate:
	cd infra/terraform && terraform init -backend=false && terraform fmt -check -recursive && terraform validate
