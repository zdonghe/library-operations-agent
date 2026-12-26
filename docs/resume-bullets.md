# Resume bullets (measured values only)

Update the Career repo only after reviewing evidence. Suggested heading:

`Library Operations Agent | Microsoft Agent Framework, C#/.NET 10, Python, MCP, React, TypeScript, SQL Server/Azure SQL (offline PoC; Azure deployment blocked) | https://github.com/zdonghe/library-operations-agent`

Measured offline/local bullets (all values from `docs/metrics.md` / `docs/evidence/`):

1. Built a solo proof-of-concept multi-agent library fine-waiver workflow with Microsoft Agent Framework (supervisor/planner/recommender) and official MCP servers in C#/.NET 10 and Python, enforcing approval-gated execution with persisted checkpoints, idempotency keys, optimistic concurrency, and an append-only SQL audit trigger; passed 24 unit + 28 integration .NET tests and 73 Python tests, with 0 unauthorized writes, 0 approval bypasses, 0 duplicate executions, and 0 nonexistent policy citations across an 88-task golden evaluation (86/88 = 97.7%; held-out 34/34).
2. Implemented a React 19 + TypeScript approval console with streaming SSE workflow steps, policy citations, evidence snapshots, tool trace, and simulated-role banner; validated with 12 Vitest tests, 4 Playwright E2E scenarios against a 5-container Docker Compose stack, and 0 axe accessibility violations; verified restart-resume after a live `docker compose restart` of the BFF (one execution, duplicate approval replayed).
3. Built section-level hybrid retrieval over 78 synthetic current policy sections (37 labeled queries; hybrid Recall@5 0.9333, MRR 0.8583; 0 non-current leaks) with a local BM25/vector/RRF emulator, and an adversarial red-team harness (21 probes; 0 attacks succeeded offline) covering direct/obfuscated injection, poisoned retrieved policy, malicious tool output, approval bypass, and data exfiltration; authored Bicep/azd infrastructure (Bicep build/lint clean) and GitHub Actions CI/CD/security workflows.

Placeholders that MUST NOT be filled until Azure/live work runs:
- `[T]` live Foundry Agent Service runs / evaluators; `[R]` live Prompt Shields on/off reduction; `[L]` live Azure p95 latency; `[cost]` measured Azure cost per workflow; `[P]` peer usability sessions (currently 0); live Azure AI Search Recall/MRR.

Do not claim: Azure deployment, live Azure AI Search/Azure OpenAI/Foundry Agent Service/Content Safety usage, Semantic Kernel code, Entra user authentication, enterprise scale, peer usability results, or production readiness.
