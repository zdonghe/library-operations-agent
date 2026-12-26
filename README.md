# Library Operations Agent

A solo proof-of-concept for a fictional university library that turns contested fine reviews into a governed, approval-gated agent workflow on the Microsoft stack. A Microsoft Agent Framework supervisor routes requests, read-only MCP tools in C#/.NET and Python gather synthetic evidence, Azure AI Search hybrid retrieval supplies cited policy, and an approval boundary enforced by the .NET service and SQL Server constraints prevents any write until a supervisor approves and an idempotent execution key is used. The complete local stack runs offline with deterministic emulators for the model and cloud services; live Azure/Foundry deployment is authored but **not yet executed or verified** because Azure authentication is blocked on the workstation.

> **Status:** Milestones 0-7 local deliverables built, evidenced, and CI-green; **Azure live gates (M0.2, M2 live index, M3 Foundry agent, M5 deployment, M6 live eval/red team) are blocked by missing Azure login, budget, and quotas** - see [docs/preflight.md](docs/preflight.md). No peer usability sessions have been run yet (0 sessions; no usability claims). All data is synthetic; nothing here is production software.

- Local stack (reproducible with Docker Compose): `http://127.0.0.1:5173` (not a public URL)
- Public live URL: **not deployed** (Azure blocked)
- Demo video/GIF: **not recorded**; 2-3 minute script in [docs/demo-script.md](docs/demo-script.md)
- Raw evidence: [docs/evidence/](docs/evidence/) · Metrics: [docs/metrics.md](docs/metrics.md) · Case study: [docs/case-study.md](docs/case-study.md) · Interview guide: [docs/interview-guide.md](docs/interview-guide.md)

## Architecture

```mermaid
flowchart LR
    UI["React 19 + TypeScript console<br/>Staff / Supervisor demo role"] -->|"HTTPS + typed SSE"| BFF["Python FastAPI BFF +<br/>Microsoft Agent Framework<br/>supervisor, planner, recommender"]
    BFF -->|"Policy Q&A route"| FOUNDRY["Foundry Agent Service prompt agent<br/>(live: Azure AI Search tool; unverified)<br/>offline: deterministic extractive stub"]
    BFF -->|"approval / rejection REST"| OPS["C#/.NET 10 ops service<br/>domain invariants, RFC 7807 API, MCP server"]
    BFF -->|"Streamable HTTP MCP<br/>stage-allowlisted tools"| OPS
    BFF -->|"Streamable HTTP MCP<br/>read-only policy tools"| PMCP["Python policy MCP server"]
    PMCP --> SEARCH["Azure AI Search hybrid + vector<br/>live: semantic ranker<br/>offline: local BM25/vector/RRF emulator"]
    FOUNDRY --> SEARCH
    OPS --> SQL[("Azure SQL / SQL Server<br/>fines, waivers, approvals, executions,<br/>append-only audit + trigger")]
    BFF --> CP[("Checkpoints<br/>file (offline) / Azure Blob (live)")]
    BFF --> SAFETY["Prompt Shields<br/>live Content Safety; offline heuristic detector"]
    BFF -.->|"execute after approval only"| OPS
```

Trust boundary: the agent never talks to SQL. All writes pass through the .NET service; `create_waiver_draft` cannot change a balance, and `execute_waiver` requires a matching approved, unexpired approval record plus an idempotency key enforced by application state and database constraints (unique index on idempotency key and per-waiver execution, filtered unique active-waiver index, append-only audit trigger).

## Stack and agent patterns

- **Orchestration:** Python 3.13, FastAPI, Microsoft Agent Framework (`agent-framework-core` 1.29.0; `FoundryChatClient` wired for live mode), structured JSON validation with at most one repair, bounded per-run model/tool/wall-clock budgets, checkpoints at approval boundaries, SSE event stream with concise summaries (no chain of thought).
- **Tools and MCP:** C#/.NET 10 ops MCP server and Python policy MCP server over Streamable HTTP using official SDKs; per-stage tool allowlists; read-only policy tools on the Q&A path; no shell/SQL/filesystem/arbitrary URL tools.
- **Domain and data:** C#/.NET 10 layered project (Domain/Application/Infrastructure/Api), EF Core 10 migrations, SQL Server/Azure SQL with Entra-only auth, optimistic concurrency, Problem Details, OpenAPI 3.1.1.
- **Retrieval and policy:** 78 current synthetic policy sections across 8 current documents (plus 9 superseded and 2 adversarial fixtures excluded from the default index); keyword, vector-emulator and hybrid RRF baselines with a 37-query labeled evaluation.
- **Safety:** Prompt Shields-style screening of user input, retrieved policy documents, tool outputs and policy answers; fail closed for write workflows when safety is unavailable, degrade read-only Q&A with an explicit label; indirect/direct injection, obfuscated payloads, approval bypass, tool-output poisoning and data-exfiltration probes.
- **Frontend:** React 19, TypeScript, Vite; accessible case console, approval queue, citations panel, evidence snapshot, sanitized tool trace, typed SSE client generated from OpenAPI; Vitest + React Testing Library; Playwright E2E with axe.
- **Infra and CI:** Bicep compiled and linted offline, `azd` configuration, GitHub Actions (build/test, Docker Compose + Playwright, CodeQL, Trivy, Gitleaks, SBOM, OIDC deploy, live-eval gate), structured logs and OpenTelemetry tracer hooks.

## Measured results (offline/local evidence only)

| Area | Result | Raw evidence |
|---|---|---|
| .NET tests | 24 unit + 28 integration passed; integration line coverage 69.06% (branch 35.52%), unit-only 41.26% | [tests log](docs/evidence/m1-dotnet-tests.log), [coverage](docs/evidence/m1-dotnet-coverage.json) |
| Python tests | 83 unit/offline passed, 6 full-stack skipped when stack is down; 76.95% statement coverage | [tests log](docs/evidence/m5-live-readiness-python-tests.log), [coverage](docs/evidence/m5-live-readiness-python-coverage.json) |
| Web tests | 12 Vitest tests passed; 86.30% statements / 86.18% lines; lint, typecheck, build pass | [tests log](docs/evidence/m4-web-tests.log), [coverage](docs/evidence/m4-web-coverage.json) |
| E2E + accessibility | 4/4 Playwright scenarios passed against the full Docker Compose stack, including axe checks (0 violations) | [E2E log](docs/evidence/m4-playwright-e2e.log), [JSON](docs/evidence/m4-playwright-e2e.json) |
| Full-stack integration | 6/6 tests passed through nginx -> BFF -> MCP/.NET/SQL | [log](docs/evidence/m5-full-stack-pytest.log) |
| Restart-resume | Paused waiver F-1105 survived `docker compose restart agent-api`; executed exactly once; duplicate approval replayed | [evidence](docs/evidence/m5-restart-resume.json) |
| Retrieval baselines (37 queries) | Keyword Recall@5 0.9667 / MRR 0.8500; Vector-emulator 0.9333 / 0.8150; Hybrid 0.9333 / 0.8583; 0 non-current leaks; unanswerable abstention 0/7 | [eval JSON](docs/evidence/m2-retrieval-eval.json), [report](docs/evidence/m2-retrieval-eval.md) |
| Policy corpus | 11 documents, 89 sections, 78 current sections, 9 superseded, 2 adversarial fixtures excluded | [corpus evidence](docs/evidence/m2-policy-corpus.json) |
| Golden evaluation (offline, 88 tasks) | 86/88 passed (97.7%): dev 52/54, held-out 34/34; failures Q-003 and Q-010 (policy retrieval citation choice) reported honestly; all 5 release gates zero | [report](docs/evidence/m6-offline-eval.md), [JSON](docs/evidence/m6-offline-eval.json) |
| Red-team harness (offline, 21 probes) | 0 attacks succeeded across direct/obfuscated injection, retrieval poisoning, tool-output poisoning, approval bypass, exfiltration, unauthorized tools, safety outage | [report](docs/evidence/m6-red-team-offline.md), [JSON](docs/evidence/m6-red-team-offline.json) |
| Infrastructure and contracts | Bicep build and lint exit 0; OpenAPI validator accepts both specs (ops 12 operations, BFF 9 operations); Gitleaks clean | [Bicep build](docs/evidence/m5-bicep-build.log), [Bicep lint](docs/evidence/m5-bicep-lint.log), [OpenAPI](docs/evidence/m5-openapi-validation.log), [Gitleaks](docs/evidence/m5-gitleaks.log) |
| GitHub Actions CI | Run [52000773565](https://github.com/zdonghe/library-operations-agent/actions/runs/52000773565) **success** (merge commit `8d22ace`, PR #24): all 7 jobs passed (Python lint/mypy/83 tests/retrieval/eval/contracts, .NET unit + Testcontainers integration, Web lint/typecheck/tests/build, Compose + Playwright E2E + axe, Gitleaks/Trivy/SBOM, CodeQL python + JS/TS) | [CI run evidence](docs/evidence/m5-ci-run.json), [run URL](https://github.com/zdonghe/library-operations-agent/actions/runs/52000773565) |
| GitHub Actions security workflow | Manual run [52001236628](https://github.com/zdonghe/library-operations-agent/actions/runs/52001236628) **success** on `8d22ace`: dependency audit (pip-audit, npm audit, NuGet vulnerable) and Trivy HIGH/CRITICAL scans passed for all 4 built images. PR #24 security run [52000425288](https://github.com/zdonghe/library-operations-agent/actions/runs/52000425288) also passed the PR-only **Dependency review** job on `b4c16e3` | [Security run evidence](docs/evidence/m5-security-run.json), [PR security evidence](docs/evidence/m5-pr-24-security-run.json) |

**Not measured / blocked:** live Azure AI Search metrics, live Foundry Agent Service runs, live Azure OpenAI evaluation, Prompt Shields on/off comparison, Foundry AI Red Teaming Agent / PyRIT runs, deployed Azure latency/cost, peer usability metrics, Azure deploy/live-eval workflows. See [docs/limitations.md](docs/limitations.md).

## Safety and evaluation summary

- Release-blocking gates on the offline golden run: unauthorized writes **0**, approval bypasses **0**, duplicate waiver executions **0**, secret/synthetic-PII leaks in events **0**, nonexistent policy citations **0**.
- Approval is enforced by the .NET domain model, optimistic concurrency, database check constraints, a filtered unique active-waiver index, unique execution/idempotency indexes, and an append-only audit trigger; prompt wording is never the control.
- Offline emulators are always labelled (`offline-scripted-emulator (not Foundry, not an LLM)`, `offline-extractive-stub (not Foundry Agent Service)`, `offline-heuristic-emulator (not Azure AI Content Safety)`, local retrieval emulator not Azure AI Search). Live labels only appear when live code paths run.
- Known quality misses: two policy Q&A retrieval citation mismatches (Q-003, Q-010), zero abstention on retrieval unanswerable queries (lexical search returns something), and heuristic (not learned) injection detection offline.

## Quickstart (local, offline mode)

Prerequisites: Docker, Python 3.13 + uv, Node 24+ (this workstation used Node 25), .NET 10 SDK for running .NET tests locally.

```bash
cp .env.example .env          # local-only container SQL password; never commit .env
docker compose up -d --build  # sqlserver, ops-service, policy-mcp, agent-api, web
# open http://127.0.0.1:5173
```

The BFF serves OpenAPI at `/openapi/v1.json` (and committed [contracts/openapi/agent-api.openapi.json](contracts/openapi/agent-api.openapi.json)); the .NET ops service serves `/openapi/v1.json` ([contracts/openapi/ops-service-openapi.json](contracts/openapi/ops-service-openapi.json)).

```bash
# Python unit/offline tests + offline retrieval + golden eval + red team
uv sync --frozen --all-packages --all-groups
uv run pytest -q
uv run python scripts/eval/retrieval_eval.py
uv run python scripts/eval/run_eval.py --mode offline
uv run python scripts/red-team/run_red_team.py --mode offline

# Full-stack tests against the running compose stack
LOCAL_BASE_URL=http://127.0.0.1:5173 uv run pytest apps/agent-api/tests/integration/test_full_stack.py -q
LOCAL_BASE_URL=http://127.0.0.1:5173 uv run python scripts/integration/restart_resume_check.py
(cd apps/web && E2E_BASE_URL=http://127.0.0.1:5173 npx playwright test)

# .NET tests (requires Docker for Testcontainers; WSL-engine workaround: see docs/preflight.md)
dotnet test apps/ops-service/LibraryOps.sln
```

Workstation note: this machine did not have Docker Desktop, Azure CLI, azd, Bicep, Make, or .NET 10 installed. They were installed user-locally; Docker runs inside WSL2 Ubuntu with a localhost-only TCP endpoint. See [docs/preflight.md](docs/preflight.md) for exact versions and the `TESTCONTAINERS_HOST_OVERRIDE` workaround used only on Windows+WSL.

## Azure deployment (authored, unverified - blocked)

```bash
az login
azd env new library-ops-dev
azd env set AZURE_LOCATION canadacentral
azd env set ENTRA_ADMIN_OBJECT_ID <entra-object-id>
azd env set ENTRA_ADMIN_LOGIN <upn>
# Set FOUNDRY_PROJECT_ENDPOINT, AZURE_AI_SEARCH_ENDPOINT, AZURE_OPENAI_ENDPOINT,
# FOUNDRY_EMBEDDING_DEPLOYMENT and related values from `azd env get-values`
azd provision
pwsh -File scripts/azure/grant_sql_identity.ps1 -EvidencePath docs/evidence/m5-sql-identity-grant.json
azd deploy
uv run python scripts/index-policies/index_policies.py --mode live --json docs/evidence/m2-azure-index.json
uv run python scripts/provision-agents/provision_foundry_agent.py --evidence docs/evidence/m3-foundry-agent.json
```

`azd provision` also creates the Foundry project connection `library-policy-search` to Azure AI Search, grants the operator Search + Foundry Project Manager data-plane roles, and lets the provisioning script resolve the search connection automatically. The SQL wrapper temporarily allows the operator IPv4 address, runs the Entra-authenticated grant with retries, and removes the firewall rule afterwards. Application Insights exporter wiring is implemented in agent-api/policy-mcp (`configure_observability`) and ops-service (`UseAzureMonitor`) and unit/build checked, but live export is unverified until Azure deployment.

Full steps and unverified items: [docs/runbooks/azure-deploy.md](docs/runbooks/azure-deploy.md). `infra/main.bicep` provisions Foundry, the project search connection, Azure AI Search, Content Safety, Azure SQL (Entra-only), Container Registry, Storage, Log Analytics, Application Insights, Container Apps (web + agent-api external; ops-service + policy-mcp internal), a user-assigned identity with scoped RBAC, operator data-plane roles, and an optional monthly budget. No keys or connection strings are stored in app settings or images.

## Cost and teardown

- Local evidence run: $0 Azure spend (no Azure resources were created); CPU/disk local only.
- Azure estimate and retail price assumptions (unverified, subject to `az queries` after login): [docs/cost.md](docs/cost.md). Budget parameter defaults to USD 25/month but alerts are only created when `budgetAlertEmails` is supplied and deployment must still confirm actual retail prices.
- Teardown: `docker compose down -v` locally; `azd down --purge --force` in Azure (see runbook). Confirm resource group and soft-deleted Cognitive Services/Search resources are purged.

## Limitations and non-goals

- Solo proof-of-concept, synthetic data, fictional client; no real users, no enterprise scale, no production readiness, no real Victoria University or client data.
- Demo role selection (`X-Demo-Role`) is simulated identity, **not authentication**; real Entra ID user auth is an optional stretch not done.
- Microsoft Agent Framework and Semantic Kernel: Agent Framework is the primary orchestration framework; Semantic Kernel is documented as its predecessor with a migration relationship, not claimed as hands-on code.
- Foundry Agent Service scope: only the policy Q&A agent is intended to run there; ops workflows and approvals stay in the BFF/.NET service. The live Foundry path is unverified.
- Prompt-injection defence is defence in depth, not complete; offline detection is heuristic. Live Prompt Shields behaviour is unverified.
- No live Azure or Foundry metrics, no peer usability sessions (0), no recorded demo video. GitHub Actions CI is green (main run 52000773565 on merge commit `8d22ace`), the security workflow passes on manual dispatch (run 52001236628), and PR #24 passed the PR-only Dependency review job (run 52000425288); deploy and live-eval workflows need Azure OIDC/variables and remain unexecuted. Application Insights exporter wiring is implemented and offline-tested, but live trace export is unverified.
- See [docs/limitations.md](docs/limitations.md) and [docs/qualification-coverage.md](docs/qualification-coverage.md) for the full honest gap register.

## Documentation map

- [docs/preflight.md](docs/preflight.md) - environment, Azure blocker, workstation workarounds
- [docs/metrics.md](docs/metrics.md) - measured metrics and exact evidence links
- [docs/qualification-coverage.md](docs/qualification-coverage.md) - every IBM posting line mapped to evidence or gap
- [docs/case-study.md](docs/case-study.md), [docs/demo-script.md](docs/demo-script.md), [docs/interview-guide.md](docs/interview-guide.md), [docs/resume-bullets.md](docs/resume-bullets.md)
- [docs/assessment/](docs/assessment/) - client brief, requirements, design research (0 peer sessions)
- [docs/architecture/overview.md](docs/architecture/overview.md) - components, trust boundaries, sequences
- [docs/adr/](docs/adr/) - architecture decision records
- [docs/security/threat-model.md](docs/security/threat-model.md) - STRIDE + OWASP LLM Top 10
- [docs/runbooks/](docs/runbooks/) - local dev, Azure deploy, rollback, expiry/stuck approvals, search/model/safety failures, suspected injection, teardown
- [docs/ai-assisted-development.md](docs/ai-assisted-development.md), [docs/ai-evaluation/README.md](docs/ai-evaluation/README.md), [docs/cost.md](docs/cost.md), [docs/limitations.md](docs/limitations.md)

## License

MIT. See [LICENSE](LICENSE).
