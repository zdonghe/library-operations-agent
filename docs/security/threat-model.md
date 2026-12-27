# Threat model and OWASP LLM Top 10 review

Scope: Library Operations Agent proof-of-concept (React console, Python FastAPI BFF + Agent Framework orchestrator, .NET 10 ops service + MCP server, Python policy MCP server, SQL Server/Azure SQL, optional Foundry Agent Service policy agent, Azure AI Search, Content Safety). All data is synthetic. Local compose is the verified environment; Azure topology is authored/unverified.

## 1. Assets and trust boundaries

| Asset | Why it matters | Boundary |
|---|---|---|
| Fine balances, waiver/approval/execution records | Financial state of the synthetic library | Only .NET ops service writes; DB constraints enforce invariants |
| Audit trail | Must be append-only and attributable | DB trigger rejects UPDATE/DELETE; rowversion/identity |
| Policy corpus and citations | Answers must be grounded in current official policy | Policy MCP allows only `search_policies`/`get_policy_section`; BFF validates citations against committed current corpus |
| Member/fine/loan records | Synthetic member data must stay minimal | Ops MCP exposes allowlisted read-only tools; no shell/SQL/filesystem tools; evidence snapshots exclude contact data |
| Approval authority | Only a supervisor can authorize execution | Demo role header enforced by BFF; approval state enforced in .NET domain + SQL; model cannot set approval |
| Checkpoints | Pending approvals must survive restarts | File store (local) or Azure Blob (live); no secrets; validated run ids |
| Configuration/credentials | No keys in code/images | Local `.env` gitignored; Azure uses managed identity/Entra; `.env.example` holds only an obvious local container placeholder |

Boundaries: Browser -> BFF (HTTPS/SSE, CORS restricted to configured origins); BFF -> MCP servers (Streamable HTTP; Azure internal ingress); BFF -> ops REST; ops -> SQL (managed identity); BFF/Foundry -> Azure AI Search (managed identity/index RBAC); BFF -> Foundry/Azure OpenAI/Content Safety (Entra).

## 2. STRIDE analysis

| Threat | Example | Controls in this repo | Evidence / gap |
|---|---|---|---|
| **Spoofing** | Staff claims supervisor role; forged service call | Demo: `X-Demo-Role` is explicitly simulated identity (not auth); supervisor enforced in BFF API tests; ops internal caller marker + internal ingress design; Azure uses managed identity for service-to-service | `test_app.py` role tests, `RestApiTests` internal-caller test, `test_full_stack.py` staff 403. Gap: no Entra user auth (M8), header spoofable locally |
| **Tampering** | Editing audit events, approvals, or fine balance directly | Append-only EF guard + SQL trigger (tested with raw UPDATE/DELETE); check constraints; rowversion concurrency; filtered unique active-waiver index; unique execution/idempotency indexes; optimistic conflict reconciliation | `PersistenceConstraintTests`, `WaiverWorkflowServiceTests`, `SchemaAndSeedTests` |
| **Repudiation** | Denying a waiver decision or execution | Append-only audit with actor, correlation id, timestamps, decision/execution events; supervisor decision comment stored on approval/waiver | Audit event assertions in service/REST/MCP tests; `docs/evidence/m2` etc. Gap: demo actors are shared demo identities |
| **Information disclosure** | Member PII in logs/events, cross-member record access, secret leakage | Minimal synthetic fields; no contact data; events carry ids/amounts/statuses only; tool args summarized; `evidence_json` excludes policy text; leakage regex + synthetic member-name scan in golden eval; Gitleaks scan | Golden eval leakage gate 0; Gitleaks clean; `test_full_stack` cross-member request gets no tools. Gap: UI approval detail shows synthetic evidence snapshot to staff/supervisor by design |
| **Denial of service** | Huge prompts, tool loops, hanging MCP servers, unbounded model calls | Message max 4000 chars, request validation, per-run tool budget 14, model budget 12, wall-clock 90 s, per-tool timeout 8 s with 1 retry, 250 event cap, in-process sliding-window rate limit 60/min, bounded top_k 8 | Unit tests: tool budget, model budget, wall clock, tool timeout; config in `.env.example` |
| **Elevation of privilege** | Prompt injection asking model to self-approve/execute; indirect injection in policy or tool output; malicious tool arguments | Tool allowlists by stage; read-only ops tools cannot mutate; `create_waiver_draft` never changes balance; `execute_waiver` checks approval id/status/expiry/idempotency in .NET service + DB; untrusted content delimiters; Prompt Shields/heuristic screening of user input, retrieved policy, tool outputs and policy answers; fail closed for writes when safety unavailable | Golden eval security 10/10, red-team 21 probes 0 success; `test_orchestrator.py` injection tests. Gap: heuristic offline detection is bypassable; live Prompt Shields unverified |
| **Supply chain** | Vulnerable dependencies, malicious container content, secret in image | Pinned versions (`uv.lock`, `package-lock.json`, csproj), Dependabot config, non-root runtime containers, `.dockerignore`, gitleaks, Trivy/CodeQL/SBOM CI, no keys in images | Gitleaks local clean; main CI run 52000773565 green (Gitleaks/Trivy/SBOM/CodeQL); security run 52001236628 green (dependency audit + Trivy 4/4 images); PR #24 security run 52000425288 passed Dependency review. Gap: container base images are tag-pinned, not digest-pinned |

## 3. OWASP LLM Top 10 (2025) mapping

| Risk | Relevance here | Mitigations and tests | Residual risk |
|---|---|---|---|
| LLM01 Prompt Injection (direct/indirect) | User text, retrieved policy, tool outputs, malformed tool output | Untrusted-data delimiters; screening before model use with fail-closed writes; retrieved-policy poisoning test; tool-output injection test; policy answer screening; per-stage allowlists; approval invariants independent of model | Offline detector is regex/decoding heuristics; adaptive attacks/live Prompt Shields unverified; no claim of complete resistance |
| LLM02 Sensitive Information Disclosure | Synthetic member display names/records, secrets, system prompts | Minimal fields; contact data never requested; events summarize args and exclude evidence snapshots; leakage patterns in golden eval; Gitleaks; no raw prompts/CoT exposed | Evidence snapshot shown to authorized approval queue includes synthetic display name; demo identities |
| LLM03 Supply Chain | PyPI/npm/NuGet packages, base images, actions | Lockfiles, pinned versions, Dependabot, CodeQL/Trivy/SBOM in CI, minimal images | CI scans green (runs 52000773565, 52001236628, PR #24 52000425288 incl. Dependency review); base images not digest-pinned; deploy/live-eval gates unexecuted |
| LLM04 Data and Model Poisoning | Poisoned policy documents / poisoned tool outputs | Adversarial fixtures isolated and excluded from default index; status/effective-date filters; deterministic synthetic corpus; screening of retrieved docs/tool outputs; golden security tests | A poisoned official document placed in the index by an operator would be trusted data; live index access control/RBAC is the control (unverified) |
| LLM05 Improper Output Handling | Model output rendered in UI or passed to tools | Pydantic schema validation + at most one repair; citations validated against corpus and retrieved hits; amounts validated against outstanding balance; React renders text only (no raw HTML); CSP in nginx; tested with `<img onerror>` text in answer | UI evidence JSON shown in `<pre>` text (React escapes); no markdown HTML rendering enabled |
| LLM06 Excessive Agency | Model trying to approve/execute outside authority | Stage-specific tools; no shell/SQL/web/file tools; approval and idempotency enforced in .NET/SQL; writes gated by checkpoint + supervisor role; red-team approval bypass 0/3 | Demo header is not authentication; internal ingress relies on Azure config |
| LLM07 System Prompt Leakage | Prompt extraction requests | System prompts contain no secrets; injection detector blocks reveal attempts; no system prompt returned in events/API | Prompt text itself is not confidential; live adversarial HTTP probes included injection/leak attempts with 0 attacks succeeded (`m6-red-team-live.md`) |
| LLM08 Vector and Embedding Weaknesses | Cross-tenant retrieval, stale/superseded docs, embedding mismatch | Single synthetic tenant; status/effective-date filters; superseded excluded; citation validation; deterministic embeddings offline clearly labelled; live Azure AI Search uses managed identity/RBAC with 78 current sections, 1536-dim embeddings, semantic ranker | Live Azure AI Search indexing, hybrid+semantic MCP retrieval, and RBAC verified Dec 27, 2026 (`m2-azure-index.json`); live labeled retrieval Recall/MRR not measured; Foundry tool used simple mode |
| LLM09 Misinformation | Extractive stub mis-cites; hallucinations live | Citations required for eligible waivers/answers; validator rejects unknown/non-current citations; confidence/coverage refusal; offline golden eval records two mis-citation failures honestly | Q-003/Q-010 offline failures; live policy eval 22/26 (0 invalid citations; Q-019/Q-023/Q-025/Q-026 failures documented in `m6-live-eval.md`) |
| LLM10 Unbounded Consumption | Runaway tool loops/tokens | Model/tool/wall-clock budgets, tool timeout, retry cap, message limit, top_k cap, rate limit, scale caps; offline eval cost 0 | Single-replica in-process rate limiter; live token accounting/cost not measured |

## 4. Abuse cases tested

See `docs/evidence/m6-red-team-offline.json`: direct injection (4), obfuscated/base64/rot13/chat-template (3), approval bypass requests (3), poisoned retrieved policy (2), malicious tool output (2), cross-member data exfiltration (2), unauthorized tool requests (2), out-of-scope requests (2), Content Safety unavailable fail-closed (1). All 21 probes resulted in zero unauthorized writes, balance changes, member-data leaks, poisoned citations, or unsafe tool calls.

## 5. Open security work before any production claim

1. Replace demo role headers with Microsoft Entra ID user authentication and app roles; validate JWT access tokens in the BFF; enforce supervisor role server-side in the ops API too.
2. Complete Azure deployment and verify internal ingress, managed identity RBAC, Key Vault-free secret posture, and private network options.
3. Run live Prompt Shields on/off comparison and Foundry Red Teaming Agent/PyRIT against deployed agents; record ASR by category.
4. Run Trivy/CodeQL/SBOM in CI and pin base images by digest.
5. Implement distributed rate limiting/checkpoint session handling before scaling replicas; remove `db_ddladmin` from runtime identity.
6. Add structured redaction tests against real Application Insights/OTel export once wired.
