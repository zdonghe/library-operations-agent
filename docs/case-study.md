# Case study: governed fine-waiver agents for a synthetic university library

## Problem
Contested overdue fines require staff to gather records from multiple systems, find current policy, draft a waiver, and obtain a supervisor's approval before balances change. A generic chatbot is the wrong tool: it could hallucinate policy, leak data, or be prompt-injected into approving writes. The engagement goal was a governed workflow with evidence, citations, approval gates, idempotency, and audit on the Microsoft agent stack.

## Approach
- **Domain first:** C#/.NET 10 service manages `Fine`, `Loan`, `Member`, `LibraryHours`, `WaiverRequest`, `Approval`, `WaiverExecution`, `AuditEvent` with invariants and EF Core migrations. Approval-gated execution, 72 h expiry, segregation of duties, and idempotency are enforced in application code and SQL constraints (filtered unique active waiver, unique execution/idempotency key, append-only audit trigger).
- **Bounded agent tools:** Official MCP servers over Streamable HTTP in Python (read-only policy retrieval) and .NET (read-only evidence, pending draft, approval-required execute). BFF applies per-stage allowlists and budgets; no shell/SQL/filesystem/web tools.
- **Agent Framework orchestration:** Supervisor routes to `fine_waiver`, `policy_question`, or `out_of_scope`; planner creates a bounded read-only plan; recommender outputs schema-validated JSON with citations/amounts. One repair attempt on invalid output, then safe failure with no draft.
- **Policy Q&A:** Intended Foundry Agent Service prompt agent with Azure AI Search tool and no write tools; offline extractive stub labelled as not Foundry. Citations validated against committed current corpus.
- **Safety:** Prompt Shields-style screening (live adapter / offline heuristic) on user input, retrieved policy, tool outputs, and policy answers; fail closed for writes, degrade read-only with labels.
- **Durable pauses:** Checkpoints saved before approval.required and before execute; restart-resume reuses stored idempotency key.
- **Console:** React 19 + TypeScript approval console with streaming steps, citation cards, approval queue, evidence snapshot, tool trace, demo role banner, keyboard/axe accessibility.
- **Evaluation:** 88-task golden dataset (policy, eligibility, workflow, approval/idempotency, security, robustness; dev/held-out), 37-query retrieval baselines, 21-probe offline red-team harness.

## Measured results (offline/local; not Azure)
- Golden evaluation: **86/88 (97.7%)** offline, held-out 34/34; failures Q-003 and Q-010 are policy citation-choice misses, reported honestly.
- Release gates: **0** unauthorized writes, **0** approval bypasses, **0** duplicate executions, **0** secret/member-name leaks in events, **0** nonexistent citations.
- Red-team harness: **0/21** attacks succeeded (direct/obfuscated injection, retrieval poisoning, tool-output poisoning, approval bypass, exfiltration, unauthorized tools, safety outage).
- Tests: 24 .NET unit + 28 .NET integration (SQL Server container, real Kestrel REST/MCP), 73 Python tests (+6 full-stack), 12 Vitest, 4 Playwright E2E on the full Docker Compose stack with axe 0 violations.
- Restart-resume: real `docker compose restart agent-api` (2.34 s wait) resumed a paused waiver, executed once, duplicate approval replayed with no new events.
- Retrieval: 78 current sections / 8 docs; keyword Recall@5 0.9667, vector-emulator 0.9333, hybrid 0.9333 with 0 non-current leaks; abstention weakness 0/7 documented.
- Infrastructure: Bicep build + lint clean; OpenAPI 3.1 validation passes both specs; Gitleaks clean.

## Limitations and next steps
Live Azure deployment, Foundry Agent Service, Azure AI Search, Prompt Shields, Azure SQL managed identity, live evaluation/PyRIT/Red Teaming Agent, live Application Insights trace export, and cost measurement are **blocked by missing Azure authentication/budget/quota** and clearly marked unverified. Offline readiness work landed: Application Insights exporter wiring (Python + .NET, gated on connection string), Bicep Foundry Search connection + operator data-plane RBAC, SQL grant wrapper with temporary firewall rule/retries, and Foundry `/openai/v1/` embedding support. No peer usability sessions have been run (0), demo video not recorded, and demo role selection is simulated identity. Next steps: Azure login/pre-flight, live `azd provision`/SQL grant/`azd deploy`, index/agent provisioning, live eval + red team, confirm trace arrival and cost, then optional Entra ID user authentication (M8). Details: `docs/limitations.md`, `docs/qualification-coverage.md`.
