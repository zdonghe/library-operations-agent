# Limitations and unverified items

This project is a solo proof-of-concept with synthetic data and a fictional library client. It is not production software. This file is the authoritative list of what is not done, not verified, or deliberately out of scope.

## 1. Live Azure validation: executed Dec 27, 2026; remaining gaps

On Dec 27, 2026 the stack was provisioned and deployed in `westus3` on an Azure for Students subscription (`spendingLimit: On`, prepaid credit only, no payment method), exercised live, and torn down with `azd down --purge --force`. Raw evidence is under `docs/evidence/`. Verified live:

- Subscription/region preflight, provider registration, model quotas, and `azd provision` / `azd deploy` / `azd down` (`m0-azure-preflight.json`, `m5-live-deployment.json`).
- Azure AI Search index (78 sections, 1536-dim `text-embedding-3-small`, semantic config) and live hybrid+semantic queries through policy MCP; Foundry policy agent Search tool used `simple` query mode after vector/hybrid modes returned `tool_user_error` (`m2-azure-index.json`).
- Foundry account/project/model deployments and Foundry Agent Service prompt agent `library-policy-qa` version 4 with validated citations (`m3-foundry-agent.json`).
- Azure OpenAI chat/embeddings; live Agent Framework supervisor routing, waiver planning, recommendation, MCP reads, and policy MCP retrieval.
- Azure AI Content Safety Prompt Shields live calls at input/answer/retrieved-policy/tool-output stages; no on/off comparison was run.
- Azure SQL Entra-only server/database, managed-identity grants, EF migrations/seed, live reads and approval-gated execution, duplicate-approval replay with no second execution (`m5-sql-identity-grant.json`, `m5-live-workflow.json`).
- Application Insights / Log Analytics live telemetry (`m5-appinsights-live.json`); Azure Blob checkpoint container created, but a live restart-resume against Blob was not run.
- Live policy Q&A evaluation: 22/26 passed (dev 15/17, held-out 7/9); failures Q-019, Q-023, Q-025, Q-026; 0 invalid citations, 0 safety-degraded runs, 0 ops-tool calls on policy path.
- Live adversarial HTTP suite: 16 probes executed, 0 attacks succeeded, 5 fixture-only probes skipped.

Still **not verified or not executed**:

- Actual Azure spend/credit consumption: `az consumption usage list` returned HTTP 422 for the Azure for Students offer; no out-of-pocket charge is possible under `spendingLimit: On`.
- Foundry built-in judge evaluators and Foundry AI Red Teaming Agent / PyRIT.
- Live Prompt Shields enabled-vs-disabled comparison; living poisoned-policy/tool-output injection probes and safety-outage live test.
- Live evaluation of workflow/eligibility/approval golden tasks (live eval covered policy Q&A only; full live workflow smoke is separate).
- Live Blob checkpoint restart-resume path (only local file checkpoint restart-resume verified).
- Handler identity `X-Demo-Role` is still simulated identity, not Entra ID user authentication.
- GitHub Actions `deploy.yml` and `live-eval.yml` are authored but not executed via OIDC; live validation was run manually.
- Foundry prompt agent uses Search `simple` mode; hybrid semantic retrieval is verified on the policy MCP path, not in the Foundry tool.
- Container Apps cold-start and load/concurrency beyond the single workflow and eval probes.

## 2. Offline emulators are not the real services

- Offline model: `ScriptedChatClient` in Agent Framework returns deterministic JSON from rule-based `offline_brain.py`. It is not an LLM, not OpenAI, not Foundry.
- Offline policy answer: extractive stub over local retrieval; label `offline-extractive-stub (not Foundry Agent Service)`. It can mis-cite lexically similar sections (Q-003, Q-010 failures).
- Offline retrieval: local BM25 + deterministic feature-hashing vector emulator + RRF. Not Azure AI Search and not a neural embedding model.
- Offline safety: regex/decoding heuristics in `OfflineInjectionDetector`. Not Azure AI Content Safety and not a complete injection defence.
- Offline services in unit/golden tests: in-memory fakes for ops-service and policy MCP (the real services are used in the .NET integration tests, compose E2E, full-stack pytest, and restart-resume check).

## 3. Product and evaluation gaps

- Offline golden evaluation is 86/88 with 2 honest retrieval citation failures; held-out split 34/34. Live policy Q&A evaluation is 22/26: Q-019 was refused instead of answered; Q-023, Q-025, Q-026 were answered with citations where the offline suite expected refusal. Offline and live pass rates are small synthetic-dataset results and do not predict production quality.
- Retrieval baseline abstention on unanswerable retrieval queries is 0/7; refusal relies on the agent/policy-answer layer and confidence heuristics.
- Offline policy Q&A is extractive (returns one section's text) rather than a synthesized multi-section answer.
- Live prompt-agent behavior is verified on 26 policy tasks; it does not follow the offline refusal policy on 3 of 4 live failures. Foundry built-in judge evaluators were not run.
- 21 deterministic red-team probes offline and 16 live HTTP probes (0 successes); no adaptive/LLM red teaming, Foundry AI Red Teaming Agent, or PyRIT run. 5 fixture-dependent probes (poisoned retrieval/tool output, safety outage) remain offline only.
- Heuristic offline injection detection has bypass risk; the real controls are least-privilege tools, approval enforcement in .NET/SQL, output validation, untrusted-data wrapping, and audit.
- No peer usability sessions (0 of 3-5 planned). No usability claims. `docs/assessment/design-research/README.md` contains the protocol for the owner to run them.
- No recorded demo video/GIF (script exists).
- No real Entra ID user login in the demo (role selector is simulated; M8 stretch not started).
- No load testing or enterprise-scale claims; concurrency evidence is limited to two concurrent approval/execution calls in integration tests.
- No Kubernetes/OpenShift or AKS evidence; Container Apps is the intended target.
- No C# Semantic Kernel code; Agent Framework is primary and Semantic Kernel is documented only as its predecessor/migration context.
- No custom model training/fine-tuning; none claimed.

## 4. Operational gaps of the PoC itself

- Rate limiting and the SSE event queue are in-process (single replica); not a distributed guarantee. The Azure Bicep uses maxReplicas=1 for the dev PoC.
- Demo identity headers (`X-Demo-Role`) are trivial to spoof; the ops service internal-caller header is a marker, not authentication. Trust boundary in Azure relies on internal ingress plus approval/idempotency invariants; in local compose, ports are bound to 127.0.0.1.
- SQL migration on startup requires `db_ddladmin` for the runtime identity; production should use a separate deployment identity.
- GitHub Actions CI is green on main run 52000773565 (merge commit `8d22ace` after PR #24; 7/7 jobs: Python 83 tests, .NET unit+integration, Web, Compose/Playwright E2E+axe, Gitleaks/Trivy/SBOM, CodeQL python and JS/TS; evidence `docs/evidence/m5-ci-run.json`). The first CI run failed at security action setup because the Trivy action tag was invalid; action versions were fixed and CI re-run succeeded. A manual `security.yml` run then exposed HIGH/CRITICAL CVEs in unpinned base-image packages: Python base system packages `msgpack 1.1.2`, `setuptools 70.3.0`, `urllib3 2.7.0` plus pip-vendored pins (`pip/_vendor/vendor.txt`), and nginx 1.30.6-r1 on Alpine 3.24 with module pins. Fixed by upgrading the three Python packages and removing pip from the runtime stages, moving web to `nginxinc/nginx-unprivileged:1.30.6-alpine` with `apk upgrade`, removing optional nginx modules pinned to the old ABI, and installing nginx 1.30.9-r0. Local Trivy rescans of all four images exit 0 (`docs/evidence/m5-trivy-image-scan.log`); the rebuilt compose stack was re-smoke-tested healthy. Manual security workflow run 52001236628 on `8d22ace` is green (dependency audit `pip-audit`/`npm audit`/NuGet + Trivy for all four CI-built images; evidence `docs/evidence/m5-security-run.json`); PR #24 security run 52000425288 on `b4c16e3` also passed the PR-only Dependency review job (`docs/evidence/m5-pr-24-security-run.json`), closing that gap. `deploy.yml` and `live-eval.yml` are authored but unexecuted (need Azure OIDC/variables and a deployed environment). Local Gitleaks was also run clean.
- Initial Dependabot major-version PRs (TypeScript 7, .NET 11 images, xunit runner 4, action majors) and later Docker base-image tag PRs (#21-23: Python 3.15-slim, nginx-unprivileged 1.31-alpine) were closed as incompatible with the verified pinned stack; their PR checks on stale branches were the only failing CI runs. Dependabot config ignores semver-major updates (plus explicit `python` and `nginxinc/nginx-unprivileged` Docker base tags) and groups minor/patch updates. Repository dependency graph, Dependabot alerts/security updates, secret scanning and push protection are enabled.
- Application Insights exporter wiring is implemented: Python `agent-api`/`policy-mcp` call `configure_observability` -> `configure_azure_monitor` only when `APPLICATIONINSIGHTS_CONNECTION_STRING` is set; the .NET API adds `AddOpenTelemetry().UseAzureMonitor` only when the connection string is configured. Live telemetry arrival in Application Insights was verified via Log Analytics query (60-minute snapshot: 259 AppRequests, 2,488 AppDependencies, 104,996 AppTraces; evidence `docs/evidence/m5-appinsights-live.json`). Dashboards/alerts were not built.
- `.env.example` contains a clearly labelled local-only SQL Server container password; it is not used in Azure. `.env` is gitignored.
- Windows workstation tooling quirks (WSL Docker engine, user-local .NET/Azure CLI/azd, `TESTCONTAINERS_HOST_OVERRIDE`) are documented in `docs/preflight.md`; CI uses standard Linux tooling.
