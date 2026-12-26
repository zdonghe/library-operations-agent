# Interview guide (evidence-backed)

Use these answers with the repo open. Always label the project a solo proof-of-concept with synthetic data; state clearly that Azure/Foundry live gates are blocked until login/quota/budget are available.

## 1. Why Microsoft Agent Framework instead of Semantic Kernel or a direct SDK loop?
Agent Framework is Microsoft's unified successor combining AutoGen agent abstractions with Semantic Kernel enterprise features (sessions, type safety, middleware, telemetry) plus workflows. Here supervisor/planner/recommender are Agent Framework `Agent`s with a scripted `BaseChatClient` offline and `FoundryChatClient` live, and an explicit checkpointed graph controls approval boundaries because approval state must not depend on a model. Semantic Kernel is documented as predecessor only; I have not written Semantic Kernel code (ADR-0001).

## 2. What actually runs in Foundry Agent Service vs Agent Framework vs your .NET service?
Foundry Agent Service is scoped only to the read-only policy Q&A prompt agent with an Azure AI Search tool (no write tools). Agent Framework runs routing/planning/recommendation in the BFF. The .NET service manages fine/waiver/approval/execution state, invariants, REST + MCP, and SQL persistence. The live Foundry path is authored but not verified because Azure login is blocked; offline uses an extractive stub explicitly labelled "not Foundry Agent Service" (ADR-0002, ADR-0010).

## 3. How do you stop the model from approving or executing a waiver itself?
It has no approval tool. Tools are per-stage allowlisted; `create_waiver_draft` only creates a pending waiver + pending approval; `execute_waiver` requires a matching Approval row with status Approved and unexpired, plus an idempotency key. Approval is a deterministic state transition in .NET + SQL, not prompt text. Tests: 10/10 approval/idempotency golden tasks, 5 red-team approval-bypass probes blocked, staff approval returns 403 (BFF + full stack).

## 4. Explain idempotency and exactly-once execution.
Waiver creation stores an idempotency key in the checkpoint. DB unique indexes enforce one execution per waiver and one row per idempotency key. Execution service checks: same key for different waiver/approval -> 409 conflict; existing execution for waiver -> return recorded result (`replayed: true`) with no audit events; concurrent save conflicts are caught and reconciled by reloading the existing execution. Tested with sequential retries, duplicate approvals, two concurrent executions (same and different keys), a real compose E2E duplicate approval, and container restart-resume (evidence `m5-restart-resume.json`).

## 5. What happens on restart between draft and approval?
Checkpoints are persisted before `approval.required` (`awaiting_approval`) and again after approval (`approved_pending_execution`) before execution. Resume finds the checkpoint by waiver id from file/Blob store, reuses the stored key, and calls execute. Verified by restarting the real agent-api container: approval after restart completed once; duplicate approval replayed; audit had exactly seven ordered events (ADR-0008).

## 6. Why MCP and why two servers?
MCP is the named interoperability standard; official SDKs ensure protocol correctness. Splitting domains gives least privilege and clean ownership: Python policy server only retrieves policy (read-only); .NET ops server provides library/domain tools and mutates through domain invariants. No shell/SQL/filesystem/URL tools. Protocol tests list exactly 8 ops tools and 2 policy tools and verify invalid/unapproved calls return tool errors (ADR-0003).

## 7. How do you validate policy citations?
Policy MCP indexes 78 current sections; superseded and adversarial fixtures are excluded by status/default. Citations must reference current sections effective on the as-of date and present in retrieved hits. The BFF validates against the committed corpus; invalid citations cause one repair attempt, then fail safely (no draft / withheld answer). Golden gate: 0 nonexistent citations across 88 tasks. Known failures: Q-003 and Q-010 chose a lexically similar but wrong official section (reported honestly).

## 8. How did you design retrieval and evaluate it?
Section-level chunks with metadata; live Azure AI Search hybrid BM25 + vector + semantic ranker when available; offline local BM25 + deterministic feature-hashing vector emulator + RRF. 37 labeled queries: keyword Recall@5 0.9667/MRR 0.85, vector 0.9333/0.815, hybrid 0.9333/0.8583, zero non-current leaks. Weakness: 0/7 unanswerable abstention in raw retrieval; refusal is handled at answer/agent layer. No live Azure Search claim (ADR-0005, `m2-retrieval-eval.json`).

## 9. How do you defend against indirect prompt injection?
Defence in depth: retrieved policy/tool outputs treated as untrusted data wrapped in delimiters; Prompt Shields-style screening before model use (live adapter / offline heuristic); answer screening; per-stage allowlists; no write authority until .NET approval; schema validation; citation validation; append-only audit; fail closed for writes if safety unavailable. Tested direct/obfuscated/indirect retrieval/tool-output injection; offline red-team 0/21 success. I explicitly do not claim perfect injection defence; live Prompt Shields and learned attacks are unverified (threat model, ADR-0006).

## 10. What happens if Content Safety is unavailable?
Write workflow fails closed before any draft/execution (`safety.degraded` then safe `run.failed`). Read-only policy Q&A continues with explicit degraded labels/flags and UI notice. Tested in golden R-009/R-010, unit tests, red-team RT-21. Live outage behavior depends on Content Safety client error mapping and is unverified; the fail-closed logic is shared.

## 11. How is the audit trail immutable?
AuditEvent has no public update/delete API; EF change tracker rejects Modified/Deleted; SQL trigger `TR_AuditEvents_AppendOnly` throws 51000 on UPDATE/DELETE; check constraint enforces valid JSON. Integration tests bypass application code with raw SQL UPDATE/DELETE and assert errors. Correction uses compensating events (policy FIN-WAIVER-2026 §7.2, ADR-0004).

## 12. Explain the database constraints and concurrency handling.
Filtered unique index `UX_Waivers_ActiveFine` (PendingApproval/Approved), unique `UX_Approvals_WaiverId`, `UX_Executions_WaiverId`, `UX_Executions_IdempotencyKey`, check constraints for amounts/status consistency, rowversion tokens on Fine/Waiver/Approval. Two concurrent approvals: one wins, other reloads and returns the same decision; one audit pair only. Two concurrent executions: one execution row, other returns replay. Integration tests verify.

## 13. What would you do differently / what are the weaknesses?
Live gates need Azure login/quota/budget; policy Q&A offline stub mis-cites 2/26; retrieval abstention weak; injection detection offline heuristic; App Insights exporters are wired and offline-tested but live ingestion is unverified; CI and security workflows are green (runs 52000773565, 52001236628) and PR #24 passed the PR-only Dependency review (run 52000425288), but deploy/live-eval are unexecuted; zero peer usability sessions; demo auth is simulated headers; migration startup requires db_ddladmin (production should split deployment identity); SQL/Foundry API versions and role GUIDs need live verification. See `docs/limitations.md`.

## 14. How did you use AI coding tools, and what defects did tests catch?
OpenCode with DeepSeek generated much scaffold/code; GitHub Copilot optional in-editor. Tests caught real defects: EF owned collection materialization into fixed-size arrays (`NotSupportedException`), EF sum on value-converted Money, audit append-only enforcement, expired-after-approval state needing DB constraint update, MCP Python host-header 421 behind compose service names, axe landmark violation on the role fieldset, WSL Testcontainers host override, and validation of citations/amounts. Full log in `docs/ai-assisted-development.md`; I must be able to explain every file.

## 15. How is the UI accessible and safe?
Semantic landmarks/headings, labeled controls, fieldset/legend role selector, aria-live status, role=alert errors, disabled controls tied to demo role, keyboard focus styles, high-contrast palette, no raw HTML rendering of model output (React text nodes; `<img onerror>` test), CSP in nginx. Playwright + axe checks pass 0 violations on two flows; not a substitute for manual/screen-reader testing (not done).

## 16. How would you deploy and monitor this in Azure?
Bicep/azd: user-assigned identity, Foundry account/project + chat/embedding deployments, Foundry project search connection (AAD), Azure AI Search (free preferred), Content Safety, Entra-only Azure SQL, ACR (admin disabled), Storage checkpoints, Log Analytics/App Insights, Container Apps (web/agent-api external; ops/policy internal), scoped RBAC incl. operator Search/Foundry Project Manager data-plane roles, optional budget. Live deploy blocked. Monitoring: structured logs + correlation ids, OpenTelemetry spans, App Insights exporter wiring in both Python services and .NET API (offline unit/build tested, gated on `APPLICATIONINSIGHTS_CONNECTION_STRING`; live export unverified). Runbooks cover rollback, expiry, search/model/safety outages, injection, teardown (ADR-0007, runbooks).

## 17. Why Node/React choices, and how did you ensure contract alignment?
React 19 + TypeScript 5.9 (compatible with typescript-eslint/openapi-typescript peers) + Vite; generated TS schema from BFF OpenAPI (`npm run generate:api`) and committed it; typed SSE parser; Playwright E2E full compose stack. `.env`/CORS/role headers tested; UI shows runtime mode badges (offline vs live) so no emulator is mistaken for Azure.

## 18. How do you handle amounts above $100, non-waivable charges, restricted members, and appeals?
Structured recommendation rules: `> $100` -> escalate (`ABOVE_DELEGATED_AUTHORITY`), lost/damage/equipment -> deny (`NON_WAIVABLE_*`), restricted/non-active member -> deny (`MEMBER_RESTRICTED`), no documented eligible reason -> escalate; no draft is created. Appeals route to Library Manager per policy §6.1. All covered by eligibility golden tasks 15/15.
