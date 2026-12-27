# AI-assisted development record

IBM's candidate AI policy permits AI for resume clarity, interview preparation, and learning, and prohibits presenting AI-generated work as entirely one's own without disclosure or fabricating experience. This project used an AI coding agent extensively. This record documents tools, what was accepted or rejected, defects tests caught, and the human review responsibility.

## Tools used

| Tool / model | Role |
|---|---|
| OpenCode coding agent (DeepSeek V4.1 Flash model) | Scaffolded source, tests, infrastructure, and documentation; installed tooling; ran tests/builds/evaluations; diagnosed failures |
| GitHub Copilot | Available in editor; not separately tracked for code contribution in this build (do not claim Copilot-authored features) |

## Human accountability

- The repository owner must review every AI-generated file before submitting applications and be able to explain the code, tests, and tradeoffs at interview.
- Numbers in docs come only from committed commands/evidence files; AI did not hand-type test or evaluation results.
- Live Azure/Foundry validation was executed on Dec 27, 2026 with raw evidence under `docs/evidence/`; remaining gaps are labelled in `docs/limitations.md` and never claimed as working.
- Peer usability sessions were not fabricated; there are 0 sessions.

## Milestone log

### M0 - preflight and scaffold
- Accepted: repo scaffold, `.env.example`, `.gitignore`, pre-flight PowerShell script, environment JSON, pre-flight report, AI dev record, PR template, Dependabot config.
- Verified: tool versions captured by running the script; no versions invented.
- Environment actions taken by AI agent: installed .NET 10 SDK user-locally, Azure CLI zip, azd, Bicep, GNU Make, Docker CLI, enabled WSL2 systemd and installed Docker Engine in WSL Ubuntu (no Docker Desktop/admin), downloaded Playwright Chromium, installed Gitleaks, ran `gh repo create` (public), milestones/labels/issues. GitHub Project board creation failed: token missing `project` scope (recorded in preflight).
- Blocked: Azure not logged in; no subscription/quota/budget verified; no Azure resources created.

### M1 - .NET ops service
- Accepted: layered .NET 10 solution, domain aggregates/value objects/invariants, EF Core configurations and InitialCreate migration, REST + MCP servers, seeding, Dockerfile, unit/integration tests.
- Defects tests caught and fixed:
  - Embedded seed JSON path was one directory too high; fixed and manifest resource names verified.
  - EF Core owned collection materialization threw `NotSupportedException: Collection was of a fixed size` because citations were stored as an array; changed domain storage to `List<PolicyCitation>`.
  - Member summary `Sum` over a value-converted `Money.Amount` did not translate; changed to materialize converted values then sum in memory.
  - Expired-after-approval execution originally threw without persisting Expired state, leaving fine blocked by active-waiver index; added `ExpireApproved` on Approval/WaiverRequest, updated DB check constraint/migration, added audit events.
  - Self-approval (requester == approver) was not blocked; added segregation-of-duties rule and test.
  - Integration test order shared a mutated fine F-1042; switched read-only assertions to an untouched fine.
  - Testcontainers from Windows to WSL Docker timed out on `localhost`; added documented `TESTCONTAINERS_HOST_OVERRIDE` workaround (WSL IP) and auto-detection in fixture.
  - Internal execute endpoint 403 Problem Details was missing `code`/`traceId` extensions; added them.
  - Seeded library hours did not cover October fine dates; expanded seed range to 2026-09-01..2027-01-31 (153 days) and updated count test.
- Rejected/avoided: SQLite/InMemory as the main integration DB (spec requires real SQL Server constraint/transaction tests); secrets in appsettings (none).

### M2 - policy corpus, retrieval, policy MCP
- Accepted: 11 synthetic documents / 89 sections (78 current, 9 superseded, 2 adversarial excluded by default), shared Python corpus/BM25/hashing embedder/RRF/metrics library, Python policy MCP server over official `mcp` 2.4.1 (MCPServer v2 API, not legacy FastMCP), indexing script with offline dry-run and live adapter, 37-query retrieval evaluation.
- Defects/decisions:
  - Offline retrieval recall improved by conservative suffix folding in tokenizer (e.g., waived/waiver, closed/closure, assessed/assessment); evaluated honestly rather than tuning labels.
  - MCP Python v2 returned HTTP 421 Misdirected Request for service-to-service Host header `policy-mcp:8091`; fixed by configuring `TransportSecuritySettings(enable_dns_rebinding_protection=False)` for the internal read-only server and documenting the boundary.
  - Policy Q&A offline stub initially cited community FAQ over official policy; changed to prefer official current hits and refuse otherwise (policy-aligned).
- Rejected: presenting local BM25/vector as Azure AI Search; bundling superseded/adversarial docs in default index.

### M3 - Agent Framework BFF, guardrails, checkpoints
- Accepted: FastAPI BFF, Agent Framework `Agent` supervisor/planner/recommender with `ScriptedChatClient` offline and `FoundryChatClient` live wiring, explicit checkpointed workflow, safety guard (Prompt Shields adapter + heuristic offline detector), per-stage MCP allowlists, budgets/timeouts/rate limiting, OpenAPI, 51 unit/API tests + full-stack integration tests, restart-resume check.
- Defects tests/analysis caught and fixed:
  - Planner default queries did not retrieve all policy citations needed for escalation/non-waivable/damage rules; added targeted queries and allowed up to 5 queries.
  - Router misclassified "Can we waive this fine..." (missing fine id) as policy question; refined personal-request heuristics.
  - Offline policy answer could echo injected text from poisoned retrieval; added screening of policy answers and refusal/block.
  - Policy stub mis-cited FAQ; switched to official-only preference (golden failures reduced to two lexical misses).
  - Test for clock timeout used too-high limit; corrected test to exercise deadline check.
  - Test leakage regex initially flagged synthetic closure reason `(synthetic)`; refined to scan actual synthetic member display names, email/secret patterns (not generic label).
- Rejected: relying on model prompt wording for approval safety; exposing raw prompts/chain-of-thought; claiming live Foundry/Content Shield execution.

### M4 - React console and usability
- Accepted: React 19 + TypeScript 5.9 + Vite console (case console, approval queue, citations, evidence snapshot, tool trace, demo role banner), generated OpenAPI types, 12 Vitest/RTL tests, Playwright E2E + axe, Dockerfile/nginx unprivileged.
- Defects caught/fixed:
  - npm peer conflict between TypeScript 6 and openapi-typescript (peer ^5); selected TypeScript 5.9.3 satisfying both.
  - `ApiProblem` lacked a `detail` property used by UI error paths; added.
  - TypeScript 7 native vs typescript-eslint peer <6.1 avoided by TS 5.9.
  - Axe E2E caught "page content not contained in landmarks" for role fieldset/banner outside `<main>`; moved them inside main.
  - nginx internal Host header issue fixed in policy MCP (M2/3 note).
  - E2E/unit tests validated HTML injection text rendered safely and duplicate approval replay.
- Gap: peer usability sessions not run (0); no fabricated findings.

### M5 - infrastructure, CI/CD, security, observability
- Accepted: `infra/main.bicep` (Foundry, Search, Content Safety, Entra-only SQL, ACR, Storage, Log Analytics/App Insights, Container Apps internal/external split, user-assigned identity + scoped RBAC, optional budget), `azure.yaml`, parameter file, SQL grant SQL, runbooks, CI/deploy/live-eval/security workflows, threat model, Gitleaks config.
- Verification: Bicep build/lint clean; OpenAPI validation; Gitleaks clean after excluding `.venv`/`node_modules`/`docs/evidence` false positives; 5-service compose stack built and healthy; local E2E/full-stack/restart evidence captured.
- Defects/fixes:
  - Bicep linter warnings (unused var, invalid App Insights ForceHttps, ACR anonymousPull, hostingMode casing, hardcoded blob suffix, unnecessary interpolation) fixed to clean build.
  - Docker compose ops-service needed migrations on startup (seeding would fail on empty SQL); added `MigrateOnStartup` option and set in compose/Bicep.
  - Gitleaks first run flagged third-party files in `.venv` and synthetic fixture text in generated evidence; added documented allowlist excluding non-committed dependency trees and generated evidence (not source `.env`).
- First GitHub Actions main CI run (51904153227) passed Python, .NET, Web, E2E, CodeQL but failed security job setup because `aquasecurity/trivy-action@0.28.0` did not exist; updated action tags (trivy-action v0.36.0, sbom-action v0.24.4, gitleaks-action v3.0.0, dependency-review v5.0.1, azure/login v3.1.1) and re-ran: main run 51978614315 green across all 7 jobs (evidence `m5-ci-run.json`).
- Manual security workflow run 51988471780 failed Trivy image scan because Trivy sees packages inside Python/nginx base images and pip vendor metadata. Fixed Dockerfiles: upgraded system `setuptools>=78.1.1`, `urllib3>=2.8.1`, `msgpack>=1.2.3`, uninstalled/removed pip from runtime images; switched web to `nginx-unprivileged:1.30.6-alpine`, ran `apk upgrade`, removed optional nginx modules pinned to 1.30.6 ABI, installed `nginx=1.30.9-r0`. Local Trivy rescans: 4/4 images exit 0 (`docs/evidence/m5-trivy-image-scan.log`); compose stack re-smoke-tested healthy; E2E/integration evidence remains valid because app behaviour and synthetic data did not change.
- Confirmed green after the fixes: main CI run 51996166704 on commit `f6fc6b7` passed all 7 jobs, and manual security workflow run 51996179432 passed dependency audit + Trivy scans for all 4 images (`docs/evidence/m5-ci-run.json`, `docs/evidence/m5-security-run.json`).
- Follow-up CI hygiene: twelve Dependabot PRs failed checks across two rounds - nine initial major bumps (TypeScript 7, .NET 11, xunit runner 4, action majors) and three Docker base-tag PRs (#21-23: Python 3.15-slim, nginx-unprivileged 1.31-alpine) that arrived before Docker ignore rules took effect. Root causes: stale branches, incompatible majors, and the repo dependency graph not initially enabled (fixed through the vulnerability-alerts API). Closed all PRs, enabled Dependabot security updates/dependency graph, added semver-major ignores plus explicit ignores for `python` and `nginxinc/nginx-unprivileged` Docker base tags.
- Live-readiness hardening (still unverified live): wired Application Insights exporters (`azure-monitor-opentelemetry` pinned to 1.8.13 / OTel SDK 1.45.3 to stay compatible with `agent-framework-core`; `configure_observability` in agent-api + policy-mcp, `UseAzureMonitor` in .NET ops-service, no exporter without connection string); added Foundry project connection `library-policy-search` and operator data-plane RBAC in Bicep (Search Service Contributor + Search Index Data Contributor + Foundry Project Manager, container identity Foundry User + Cognitive Services User scoped to the Content Safety account for Prompt Shields); added SQL grant wrapper with temporary firewall rule/retries/sqlcmd variable; added Foundry `/openai/v1/` embedding path with `ai.azure.com` audience; added 10 Python tests (83 passed, 76.95% coverage) and Bicep build/lint clean. Deep-dependency compatibility issue caught: `azure-monitor-opentelemetry` 1.8.2 + OTel 1.46.2 raised `ImportError: LogData`; relaxed `opentelemetry-api` constraint so 1.8.13/1.45.3 resolves and imports cleanly.
- PR workflow validation: opened PR #24 (`feat/live-readiness-gaps` -> `main`); PR CI run 52000425287 (7/7 jobs) and PR security run 52000425288 (3/3 jobs, including the previously unexercised PR-only Dependency review) passed; merged as `8d22ace`; main CI run 52000773565 (7/7) and manual security run 52001236628 passed (`docs/evidence/m5-pr-24-ci-run.json`, `m5-pr-24-security-run.json`, `m5-ci-run.json`, `m5-security-run.json`).
- Live validation (Dec 27, 2026): Azure for Students `westus3` deployment, SQL identity grant, Search index, Foundry prompt agent, live Prompt Shields, waiver workflow execution/replay, live policy eval 22/26, live red-team 0/16, live App Insights telemetry verified; environment torn down with `azd down --purge --force`. Not done: OIDC deploy/live-eval workflow execution, Foundry built-in evaluators/Red Teaming Agent/PyRIT, prompt Shields on/off comparison, live poisoned-retrieval probes, cost export (student offer HTTP 422), live Blob restart-resume; local Trivy/CodeQL/SBOM runs were done in GitHub Actions.

### M6 - evaluation and red teaming
- Accepted: 88-task golden dataset (54 dev / 34 held-out), offline deterministic runner with release gates, 21-probe offline red-team harness, reports and limitations.
- Results: 86/88 passed; failures Q-003 and Q-010 reported without label edits; all release gates 0; red-team 0/21.
- Rejected: LLM judge claims offline; live eval/red-team results without Azure (live modes write blocked status only).

### M7 - consulting deliverables
- Accepted: client brief, requirements traceability, design research protocol with 0 sessions, architecture overview, 10 ADRs, 9 runbooks, cost, metrics, case study, demo script, qualification coverage, interview guide, resume bullets with placeholders, limitations, README.
- Rejected/not done: fabricated usability metrics, recorded demo video, inflated Azure claims.

## Summary of what the owner should personally verify before interviews

1. Read `orchestrator.py`, `agents.py`, `FineWaiverService.cs`, `LibraryOpsDbContext.cs`, `Approval.cs`, `WaiverRequest.cs`, and the React `App.tsx`/`ApprovalQueue.tsx`; be able to explain each.
2. Re-run the local evidence commands (`docker compose up`, pytest, dotnet test, npm test/E2E, golden eval, red team) and confirm outputs.
3. Decide whether to pursue Azure login (device code) to complete live gates; until then, use only offline-verified claims.
