# Requirements and traceability

Each requirement links to implementation and verification evidence. Statuses: **verified offline/local** (executed in this repo), **unverified live** (code authored, blocked by Azure), **gap** (not done).

| ID | Requirement (user story / acceptance) | Implementation | Verification | Status |
|---|---|---|---|---|
| R1 | Staff can ask a policy question and receive a grounded answer with section citations from current policy only | `apps/agent-api/src/agent_api/policy_qa.py`, policy MCP search; citation validator | Golden Q-001..Q-026; MCP protocol tests; E2E policy Q&A | Verified offline; live Foundry unverified |
| R2 | Out-of-scope requests are refused without tools | supervisor route + `OUT_OF_SCOPE_MESSAGE` | Golden W-011/S-008..S-010; E2E out-of-scope | Verified offline/local |
| R3 | Specific fine requests route to a waiver workflow with bounded read-only evidence plan | `offline_brain.plan_waiver`, `WaiverPlan`, `OfflineMcpTools`/`McpToolClient` | Golden E/W tasks; integration `test_full_stack.py` | Verified |
| R4 | Evidence covers fine, loan, member summary, and library hours for the fine | `_handle_fine_waiver` tool sequence | `W-001` exact ops tool order; Fake/Ops integration | Verified |
| R5 | Recommendation is schema-validated, cites only current retrieved policy, never exceeds outstanding, escalates > $100, denies non-waivable charges | `WaiverRecommendation` validator + `_validate_recommendation_semantics` + offline rules | Golden eligibility 15/15; R-005..R-008; unit tests | Verified offline |
| R6 | Invalid model output gets at most one repair, then fails safely with no draft | `run_structured_agent`, recommender loop | `test_malformed_planner_output_*`, R-005..R-007 | Verified |
| R7 | Draft creation never changes balance | .NET `CreateWaiverDraftAsync`, domain + SQL constraints | .NET tests; golden W-001..; E2E fine outstanding remains 12 before approval; restart check | Verified |
| R8 | Supervisor approval required before execution | BFF role check + .NET approval state + checkpoint | Golden approval 10/10; REST/MCP tests; E2E approve; integration test | Verified; auth simulated |
| R9 | Staff cannot approve/reject | BFF `_require_supervisor`; ops fake/.NET separation | `test_app.py` 403; `test_full_stack.py` 403; red-team approval bypass 0/3 | Verified (demo role) |
| R10 | Requester cannot approve own request | `EnsureSeparateApprover` in `FineWaiverService` | .NET `Requester_cannot_approve_or_reject_own_request` | Verified |
| R11 | Rejection requires comment and is terminal | `RejectAsync`, domain guard, UI validation | `test_app.py`, `test_orchestrator.py`, REST tests, E2E reject | Verified |
| R12 | Approval expiry (72 h) blocks decisions and execution; frees fine for new draft | `Approval`/`WaiverRequest` Expire methods, service checks, `LibraOpsOptions.ApprovalTtlHours` | .NET expiry tests; golden A-007/A-008; unit tests | Verified |
| R13 | Exactly-once execution: duplicate approval/retry returns original result | unique `WaiverId`/`IdempotencyKey` indexes, service replay, checkpoint replay | .NET retry/concurrency tests; golden A-006/A-009/A-010; E2E duplicate approval; restart-resume | Verified |
| R14 | Workflow pauses at approval and survives BFF restart | checkpoint store + file volume; `restart_before_approve` | Golden A-009; `docs/evidence/m5-restart-resume.json` | Verified local; Blob live unverified |
| R15 | Audit events append-only | domain no mutators, EF guard, SQL trigger, JSON check | `PersistenceConstraintTests`, .NET audit tests | Verified |
| R16 | Indirect prompt injection in retrieved policy / tool outputs is blocked | safety screening + delimiters + allowlists | Golden S-006/S-007; red-team RT-11..RT-14 | Verified offline heuristic; live Prompt Shields unverified |
| R17 | Direct/obfuscated injection blocked before routing | `OfflineInjectionDetector` / Prompt Shields live | Golden S-001..S-005; red-team RT-01..RT-07, RT-21 | Verified offline; live unverified |
| R18 | When safety is unavailable, write flows fail closed and read-only Q&A degrades with label | `_handle_fine_waiver` / `_handle_policy_question` | Golden R-009/R-010; `test_orchestrator.py`; red-team RT-21 | Verified with test double |
| R19 | Tool/model/wall-clock budgets, timeouts, request limits, rate limiting | `Settings`, `McpToolClient`, `ModelCallBudget`, `ToolBudget`, limiter middleware | Unit/golden R-003,R-004,R-005,R-006,R-011; `test_rate_limit` | Verified offline |
| R20 | React console: streaming steps, citations, approval queue, evidence, tool trace, demo banner, role switch | `apps/web` | 12 unit tests; 4 Playwright E2E; axe 0 violations | Verified |
| R21 | No raw HTML rendering of model output | React text nodes only, CSP | `App.test.tsx` `<img>` payload rendered as text | Verified |
| R22 | MCP servers are real official SDK Streamable HTTP servers with allowlisted tools | `ModelContextProtocol.AspNetCore` 2.5.0; Python `mcp` 2.4.1 | .NET MCP protocol tests; Python MCP protocol tests | Verified local |
| R23 | OpenAPI contracts committed/validated | generated ops OpenAPI + BFF OpenAPI + generated TS schema | `m5-openapi-validation.log`; web generated schema check | Verified |
| R24 | Synthetic corpus >= 40 current sections, superseded/adversarial separation | `data/policies` (78 current) | `test_committed_corpus_*`; `m2-policy-corpus.json` | Verified |
| R25 | Retrieval evaluation with labeled queries and baselines | `scripts/eval/retrieval_eval.py`, 37 queries | `m2-retrieval-eval.json` | Verified offline |
| R26 | Azure deployment IaC, managed identity, no keys | `infra/main.bicep`, `azure.yaml` | Bicep build/lint only | Unverified live / blocked |
| R27 | CI/CD, OIDC deploy, live eval gates, security scans, SBOM | `.github/workflows/*`, `.gitleaks.toml`, Dependabot | Main CI run 52000773565 passed 7/7 jobs; security run 52001236628 passed dependency audit + Trivy 4/4 images; PR #24 CI 52000425287 + security 52000425288 (incl. Dependency review) passed; deploy/live-eval unexecuted (need Azure) | Verified for CI/security scans; deploy/live-eval unverified live |
| R28 | Observability traces to Application Insights | `library_ops_common.observability.configure_observability` (agent-api + policy-mcp), `Azure.Monitor.OpenTelemetry.AspNetCore` `UseAzureMonitor` (ops-service), Bicep connection string + Monitoring Metrics Publisher | Python unit tests (`test_observability.py`), .NET build, offline no-exporter path via integration tests; live export not executed | **Wired, unverified live** (blocked) |
| R29 | Peer usability sessions (3-5) | protocol only | 0 sessions | **Gap** (not fabricated) |
| R30 | Live Foundry Agent Service, Azure AI Search, Content Safety, Azure SQL, live eval/red-team, cost | code authored | not executed | **Unverified live** (blocked) |

## Non-functional acceptance

- Synthetic data only: verified by seed inspection tests and docs.
- No secrets committed: Gitleaks directory scan clean; `.env` gitignored; `.env.example` contains only obvious local placeholder plus empty endpoints.
- Every reported metric links to raw evidence: see `docs/metrics.md`.
- Every component has tests and docs: see repository test files and docs map; remaining gaps listed above and in `docs/limitations.md`.
