# Architecture overview

## 1. Components

| Component | Path | Responsibility | Verified scope |
|---|---|---|---|
| Web console | `apps/web` (React 19, TypeScript, Vite, nginx) | Case console with SSE, approval queue, citations, evidence snapshot, tool trace, demo role selector | Full stack via Docker Compose + Playwright E2E, axe |
| Agent BFF / orchestrator | `apps/agent-api` (FastAPI, Microsoft Agent Framework 1.29.0) | Routing, planning, recommendation, policy Q&A, safety screening, SSE, approval resume, checkpointing, budgets/rate limit | Offline deterministic + full compose stack; live-verified Dec 27, 2026 with Foundry Agent Service, gpt-4.1-mini, and Prompt Shields |
| Policy MCP server | `apps/policy-mcp` (Python MCP SDK 2.4.1) | Read-only `search_policies` and `get_policy_section`; local emulator or Azure AI Search adapter | Real MCP Streamable HTTP locally; live-verified against Azure AI Search hybrid+semantic |
| Ops service | `apps/ops-service` (C#/.NET 10, EF Core 10) | Domain aggregates/invariants, REST API (RFC 7807), MCP server (8 tools), Azure SQL/SQL Server persistence, migrations, seeding | Unit + Testcontainers integration + compose/REST/MCP tests; live-verified on Azure SQL |
| Shared retrieval library | `libs/library-ops-common` | Corpus loader/validator, BM25, hashing embedder emulator, local index, Azure AI Search adapter, metrics | Local adapters tested; Azure Search + embedding adapters live-verified |
| Data | `data/policies`, `data/seed`, `data/eval` | Synthetic policies (78 current sections), seed members/loans/fines/hours, labeled retrieval queries, 88 golden tasks | Committed synthetic data |
| Infrastructure | `infra/main.bicep`, `azure.yaml`, `scripts/azure/` | Low-cost Azure topology, RBAC, managed identity, budget | Bicep build + lint; live-provisioned/deployed/torn down in `westus3` (`m5-live-deployment.json`) |
| CI/CD | `.github/workflows/` | CI (dotnet/python/web/e2e/security/codeql), OIDC deploy, live-eval gate, scheduled security | CI/security green; OIDC deploy/live-eval workflows authored, not executed |

## 2. Trust boundaries and data flow

1. Browser -> nginx -> BFF over HTTPS; SSE stream with typed events (`event: <name>\ndata: <json>\n\n`).
2. BFF safety screen (user input, then retrieved policy/tool outputs before they reach a model; Prompt Shields live / heuristic offline).
3. Supervisor Agent Framework agent returns strictly validated `RouteDecision` JSON. Routes: `fine_waiver`, `policy_question`, `out_of_scope`.
4. **Policy Q&A:** Foundry Agent Service prompt agent (live) with Azure AI Search tool; offline extractive stub over policy MCP. No ops tools on this route. Citations validated against committed current corpus effective on the as-of date; invalid citations withhold the answer.
5. **Fine waiver:** Planner agent returns validated `WaiverPlan` (all four read-only evidence tools + 1-5 policy queries). Worker calls ops MCP read-only tools and policy MCP `search_policies` under a shared tool budget. Safety screens tool outputs and retrieved policy. Recommender agent returns validated `WaiverRecommendation`; citations must exist in retrieved current hits and in the committed corpus, effective on as-of date; amount cannot exceed outstanding and above $100 must escalate. One repair attempt is allowed for invalid output, then the run fails safely with no draft.
6. If eligible: `create_waiver_draft` (ops MCP, stage `waiver_draft`) creates a pending waiver + pending approval in SQL; no balance change. Workflow persists a checkpoint (status `awaiting_approval`) and emits `approval.required`.
7. **Approval:** `POST /api/approvals/{waiverId}/approve|reject` requires the Supervisor demo role. Approve calls .NET REST approve; .NET enforces pending state, non-expired approval (72 h), and segregation of duties (creator cannot approve). Checkpoint is saved as `approved_pending_execution` before execute. BFF then calls `execute_waiver` (ops MCP, stage `waiver_execute`) with waiver id, approval id, and stored idempotency key. .NET re-validates approved status, matching ids, expiry, and idempotency, then atomically reduces fine balance, records execution, and appends audit events. Duplicate approvals return the recorded result with `replayed: true` and no new events/execution.
8. Reject requires a non-blank comment, transitions to terminal Rejected, never executes, and leaves the fine unchanged.
9. Expiry: pending approval past 72 h becomes Expired on decision/execution attempt; approved-but-unexpired check at execution; expired approval cannot execute; a new draft can be created after an expired/rejected request.
10. Checkpoints: offline JSON files in a Docker volume; live deployment uses Azure Blob Storage via managed identity (container provisioned, live Blob restart-resume not tested). Restart-resume is verified against the real BFF container restart (`docs/evidence/m5-restart-resume.json`).

## 3. Sequence: fine waiver approve

```mermaid
sequenceDiagram
    actor Staff
    actor Supervisor
    participant UI as React console
    participant BFF as FastAPI BFF
    participant AF as Agent Framework agents
    participant PM as Policy MCP
    participant OM as Ops MCP
    participant OPS as .NET ops service
    participant DB as SQL Server
    Staff->>UI: Ask to review F-1113
    UI->>BFF: POST /api/runs (SSE)
    BFF->>BFF: safety.screened(user_input)
    BFF->>AF: supervisor -> route fine_waiver
    BFF->>AF: planner -> WaiverPlan
    BFF->>OM: get_fine/get_loan/get_member_summary/get_library_hours
    OM->>OPS: application read use cases
    OPS->>DB: SELECT
    BFF->>PM: search_policies x5 (read-only)
    BFF->>BFF: safety screen tool outputs + retrieved policy
    BFF->>AF: recommender -> WaiverRecommendation
    BFF->>BFF: validate citations/amount/authority
    BFF->>OM: create_waiver_draft (pending only)
    OM->>OPS: create waiver + pending approval + audit
    OPS->>DB: INSERT
    BFF->>BFF: save checkpoint awaiting_approval
    BFF-->>UI: approval.required
    Supervisor->>UI: Switch to Supervisor, add comment, Approve
    UI->>BFF: POST /api/approvals/{id}/approve
    BFF->>OPS: POST /api/waivers/{id}/approve
    OPS->>DB: approval Approved + audit
    BFF->>BFF: save checkpoint approved_pending_execution
    BFF->>OM: execute_waiver(waiver, approval, idempotency)
    OM->>OPS: execute (re-validate approval/expiry/key)
    OPS->>DB: balance update, execution row, audit events (append-only)
    BFF->>BFF: checkpoint completed
    BFF-->>UI: ApprovalOutcome (execution + events)
```

## 4. Database constraints (SQL Server / Azure SQL)

- `Fines`: amount > 0, outstanding within amount, status/balance consistency check constraints, rowversion.
- `Waivers`: amount > 0, valid status, decision/execution consistency check; filtered unique index `UX_Waivers_ActiveFine` on FineId where status in PendingApproval/Approved; rowversion.
- `Approvals`: unique WaiverId, valid status, expiry > creation, decision consistency (Expired allowed with or without decision metadata), rowversion.
- `WaiverExecutions`: unique WaiverId, unique IdempotencyKey, amount > 0, FKs restrict deletes.
- `AuditEvents`: identity PK, JSON check constraint `ISJSON(PayloadJson)=1`, trigger `TR_AuditEvents_AppendOnly` rejects UPDATE/DELETE, EF change tracker guard.
- `WaiverCitations`: owned collection keyed (WaiverId, Ordinal).

## 5. Observability design

- Offline: structured JSON logs (event names, counts, latencies), OpenTelemetry tracer spans in policy search and workflow helpers; SSE events provide per-step latency for tool calls.
- Live (verified Dec 27, 2026): every container receives `APPLICATIONINSIGHTS_CONNECTION_STRING` from Bicep. `agent-api` and `policy-mcp` call `configure_observability(...)` -> `azure.monitor.opentelemetry.configure_azure_monitor` when the variable is set, and `ops-service` calls `AddOpenTelemetry().UseAzureMonitor(...)` only when configured (no exporter in local/offline runs). Live Log Analytics query confirmed telemetry from all three roles (259 AppRequests, 2,488 AppDependencies, 104,996 AppTraces in a 60-minute snapshot; `docs/evidence/m5-appinsights-live.json`); no dashboards/alerts were created. Correlation id propagates from browser through BFF to .NET `X-Correlation-Id` and audit records.

## 6. Design decisions

See `docs/adr/` for rationale: Agent Framework primary, Foundry scope restricted to policy Q&A, MCP split and allowlists, approval state in SQL, hybrid retrieval, Content Safety failure behavior, managed identity/no keys, checkpoint persistence, demo auth limitation, offline emulator honesty.
