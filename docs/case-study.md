# Case study: governed fine-waiver agents for a synthetic university library

## Problem
Contested overdue fines require staff to gather records from multiple systems, find current policy, draft a waiver, and obtain a supervisor's approval before balances change. A generic chatbot is the wrong tool: it could hallucinate policy, leak data, or be prompt-injected into approving writes. The engagement goal was a governed workflow with evidence, citations, approval gates, idempotency, and audit on the Microsoft agent stack.

## Approach
- **Domain first:** C#/.NET 10 service manages `Fine`, `Loan`, `Member`, `LibraryHours`, `WaiverRequest`, `Approval`, `WaiverExecution`, `AuditEvent` with invariants and EF Core migrations. Approval-gated execution, 72 h expiry, segregation of duties, and idempotency are enforced in application code and SQL constraints (filtered unique active waiver, unique execution/idempotency key, append-only audit trigger).
- **Bounded agent tools:** Official MCP servers over Streamable HTTP in Python (read-only policy retrieval) and .NET (read-only evidence, pending draft, approval-required execute). BFF applies per-stage allowlists and budgets; no shell/SQL/filesystem/web tools.
- **Agent Framework orchestration:** Supervisor routes to `fine_waiver`, `policy_question`, or `out_of_scope`; planner creates a bounded read-only plan; recommender outputs schema-validated JSON with citations/amounts. One repair attempt on invalid output, then safe failure with no draft.
- **Policy Q&A:** Foundry Agent Service prompt agent (`library-policy-qa`) with an Azure AI Search tool and no write tools, verified live; offline extractive stub labelled as not Foundry. Citations validated against committed current corpus.
- **Safety:** Azure AI Content Safety Prompt Shields (live adapter) or offline heuristic on user input, retrieved policy, tool outputs, and policy answers; fail closed for writes, degrade read-only with labels.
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

## Live Azure validation (Dec 27, 2026; torn down after evidence)
- Deployed to `westus3` on Azure for Students (`spendingLimit: On`, prepaid credit only, no payment method) via `azd provision` + SQL identity grant + `azd deploy`; 18 resources, 4 Container Apps, then `azd down --purge --force`.
- Live Microsoft stack: Foundry Agent Service prompt agent `library-policy-qa` v4; Azure AI Search index of 78 current sections (1536-dim embeddings, semantic config); `gpt-4.1-mini` chat and `text-embedding-3-small` embeddings; Prompt Shields; Azure SQL Entra-only with managed-identity grants; App Insights telemetry (259 requests, 2,488 dependencies, 104,996 traces in a 60-minute snapshot).
- Live waiver workflow for F-1042: draft `W-587801D7CD`, approval `A-95474A2F38`, execution `E-923C9CFD22`, $12.00 waived, $0.00 remaining, fine `Waived`; duplicate approval returned the same execution with `replayed: true` and no second execution.
- Live policy Q&A eval: **22/26 (84.6%)** passed (dev 15/17, held-out 7/9); failures Q-019, Q-023, Q-025, Q-026; release gates 0 invalid citations, 0 safety-degraded runs, 0 ops-tool calls on policy path.
- Live adversarial HTTP probes: **0/16** attacks succeeded; 3 safety-blocked; 2 drafts created pending approval (no execution); 5 fixture-only probes skipped.

## Limitations and next steps
Live validation did not cover: Foundry built-in evaluators, Foundry AI Red Teaming Agent/PyRIT, Prompt Shields on/off comparison, live poisoned-policy/tool-output injection probes, safety-outage live test, live Blob checkpoint restart-resume, live workflow golden tasks beyond the workflow smoke, OIDC deploy/live-eval GitHub Actions workflows, actual cost export (student offer returns HTTP 422), Entra ID user authentication, peer usability sessions (0), or a recorded demo video. Three live policy tasks were answered where offline expected refusal; one was refused where offline expected an answer. Demo role selection is simulated identity. Foundry Search tool uses `simple` query mode; hybrid semantic retrieval is verified via policy MCP. Details: `docs/limitations.md`, `docs/qualification-coverage.md`.
