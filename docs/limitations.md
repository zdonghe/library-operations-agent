# Limitations and unverified items

This project is a solo proof-of-concept with synthetic data and a fictional library client. It is not production software. This file is the authoritative list of what is not done, not verified, or deliberately out of scope.

## 1. Azure and live Microsoft services are blocked

Azure CLI is not authenticated on the workstation (`docs/preflight.md`), so none of the following have been executed or evidenced:

- Azure subscription selection, quota check, region confirmation, budget creation (`docs/evidence/m0-azure-preflight.json` does not exist).
- `azd provision` / `azd deploy` / `azd down`; Bicep compiles and lints offline only.
- Azure AI Search index creation, hybrid/semantic retrieval, semantic ranker availability on the chosen tier/region.
- Foundry resource/project/model deployment, Foundry Agent Service prompt agent creation and invocation, Azure AI Search tool inside Foundry, evaluation built-in evaluators.
- Azure OpenAI chat/embedding deployments; `FoundryChatClient` live routing/planning/recommendation.
- Azure AI Content Safety Prompt Shields live calls and on/off comparison.
- Azure SQL Entra-only server creation, managed-identity SQL user grant, migrations/seeding from the container identity.
- Azure Blob checkpoint storage live path.
- Application Insights / OpenTelemetry export to Azure Monitor, trace screenshots, dashboards/alerts.
- GitHub OIDC deployment, live-eval workflow, deployed smoke tests, actual Azure cost.
- Foundry AI Red Teaming Agent and PyRIT live adversarial runs.

All live code paths are written against official SDK signatures where inspected, but remain **unverified** and must not be claimed on a resume or in an interview until run.

## 2. Offline emulators are not the real services

- Offline model: `ScriptedChatClient` in Agent Framework returns deterministic JSON from rule-based `offline_brain.py`. It is not an LLM, not OpenAI, not Foundry.
- Offline policy answer: extractive stub over local retrieval; label `offline-extractive-stub (not Foundry Agent Service)`. It can mis-cite lexically similar sections (Q-003, Q-010 failures).
- Offline retrieval: local BM25 + deterministic feature-hashing vector emulator + RRF. Not Azure AI Search and not a neural embedding model.
- Offline safety: regex/decoding heuristics in `OfflineInjectionDetector`. Not Azure AI Content Safety and not a complete injection defence.
- Offline services in unit/golden tests: in-memory fakes for ops-service and policy MCP (the real services are used in the .NET integration tests, compose E2E, full-stack pytest, and restart-resume check).

## 3. Product and evaluation gaps

- Golden evaluation is offline only: 86/88 passed with 2 honest retrieval citation failures; held-out split 34/34. Offline pass rates do not predict live LLM quality.
- Retrieval baseline abstention on unanswerable retrieval queries is 0/7; refusal relies on the agent/policy-answer layer and confidence heuristics.
- Offline policy Q&A is extractive (returns one section's text) rather than a synthesized multi-section answer.
- Live policy prompt-agent behavior, prompt-injection resistance with Prompt Shields, and Foundry evaluators are unverified.
- Only 21 deterministic red-team probes offline; no live LLM red teaming or adaptive attacks.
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
- Application Insights exporter wiring is implemented: Python `agent-api`/`policy-mcp` call `configure_observability` -> `configure_azure_monitor` only when `APPLICATIONINSIGHTS_CONNECTION_STRING` is set (unit-tested gating, failure swallowing and service name); the .NET API adds `AddOpenTelemetry().UseAzureMonitor` only when the connection string is configured (build + offline integration tests cover the no-exporter path). Live telemetry arrival in Application Insights remains unverified until Azure deployment.
- `.env.example` contains a clearly labelled local-only SQL Server container password; it is not used in Azure. `.env` is gitignored.
- Windows workstation tooling quirks (WSL Docker engine, user-local .NET/Azure CLI/azd, `TESTCONTAINERS_HOST_OVERRIDE`) are documented in `docs/preflight.md`; CI uses standard Linux tooling.
