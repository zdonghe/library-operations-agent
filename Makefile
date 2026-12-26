.DEFAULT_GOAL := help

.PHONY: help preflight test test-dotnet test-python test-web e2e \
	eval-retrieval eval-offline red-team policy-corpus openapi validate \
	up down reset

help: ## Show available targets
	@grep -E '^[a-zA-Z0-9_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  %-20s %s\n", $$1, $$2}'

preflight: ## Collect local tool and environment versions into docs/evidence/m0-preflight.json
	pwsh -NoProfile -File scripts/preflight/collect_env.ps1 -OutputPath docs/evidence/m0-preflight.json

test: test-dotnet test-python test-web ## Run .NET, Python and web unit suites

test-dotnet: ## .NET unit + Testcontainers integration tests (requires Docker)
	dotnet test apps/ops-service/LibraryOps.sln

test-python: ## Python lint, typecheck and unit/offline tests
	uv sync --frozen --all-packages --all-groups
	uv run ruff format --check apps libs scripts
	uv run ruff check apps libs scripts
	uv run mypy apps/agent-api/src apps/policy-mcp/src libs/library-ops-common/src
	uv run pytest -q

test-web: ## Front-end lint, typecheck, Vitest and production build
	cd apps/web && npm ci --no-audit --no-fund && npm run lint && npm run typecheck && npm test && npm run build

e2e: ## Playwright E2E + axe against the running Docker Compose stack
	cd apps/web && E2E_BASE_URL=$${E2E_BASE_URL:-http://127.0.0.1:5173} npx playwright test

eval-retrieval: ## Offline retrieval baselines (37 labeled queries)
	uv run python scripts/eval/retrieval_eval.py

eval-offline: ## Offline deterministic golden evaluation (88 tasks, release gates)
	uv run python scripts/eval/run_eval.py --mode offline

red-team: ## Offline adversarial red-team harness (21 probes)
	uv run python scripts/red-team/run_red_team.py --mode offline

policy-corpus: ## Offline policy corpus dry run and index plan
	uv run python scripts/index-policies/index_policies.py --mode offline --json docs/evidence/m2-policy-corpus.json

openapi: ## Export the BFF OpenAPI document and regenerate web schema types
	uv run python scripts/export-openapi/export_agent_api_openapi.py
	cd apps/web && npm run generate:api

validate: ## Validate committed OpenAPI documents and Bicep build/lint
	uv run python scripts/export-openapi/validate_openapi.py
	bicep build infra/main.bicep --outdir .local-state/bicep
	bicep lint infra/main.bicep

up: ## Start the local offline Docker Compose stack
	docker compose up -d --build

down: ## Stop the local stack (keeps SQL/checkpoint volumes)
	docker compose down

reset: ## Destructively reset synthetic local state (SQL and checkpoints)
	docker compose down -v
	docker compose up -d
