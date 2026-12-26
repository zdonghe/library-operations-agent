# Pre-flight report (Milestone 0)

Captured: 2026-12-26 UTC (source date 2026-12-25).
Raw evidence: [`docs/evidence/m0-preflight.json`](evidence/m0-preflight.json).

This file records what is verified on the development workstation and what is blocked. It does not claim any Azure resource exists.

## 1. Workstation

| Field | Value |
|---|---|
| OS | Microsoft Windows 11 Home, 10.0.26300, 64-bit |
| CPU | 8 logical processors |
| RAM | 15.6 GiB |
| Disk free on C: | 523.2 GiB |
| Shell | PowerShell 7.6.11 |

## 2. Tool versions (verbatim from evidence JSON)

| Tool | Version | Notes |
|---|---|---|
| Python | 3.13.12 | Required 3.13+ |
| uv | 0.11.15 | Python env and tool runner |
| Node.js | v25.9.0 | Current; LTS-or-newer requirement satisfied |
| npm | 11.12.1 | pnpm is not installed; npm workspaces are used instead |
| .NET SDK | 10.0.405 | Installed user-locally to `C:\Users\Dong\.dotnet10`; runtime 10.0.16 |
| Git | 2.56.1.windows.2 | |
| GitHub CLI | 2.97.0 | Authenticated as `zdonghe`; scopes `gist`, `read:org`, `repo`, `workflow` |
| Azure CLI | 2.94.1 | User-local zip distribution in `C:\Users\Dong\tools\azure-cli` |
| Azure Developer CLI | 1.41.0 | Installed to user profile |
| Bicep CLI | 0.50.24 | `C:\Users\Dong\tools\bin\bicep.exe` |
| GNU Make | 4.4.1 | `C:\Users\Dong\tools\bin\make.exe` |
| Docker client | 29.10.2 | Windows CLI connecting to the local Docker engine |
| Docker engine | 29.1.3 (linux/amd64) | Ubuntu 24.04 on WSL2, systemd enabled, `docker.service` active |
| Docker Compose | v5.8.1 | CLI plugin |
| Playwright | Installed later in Milestone 4 | Chromium browser binaries are cached in the user profile |

### Workstation-specific setup notes

- The machine did not have Azure CLI, `azd`, Bicep, Make, .NET 10, or Docker before pre-flight. All were installed user-locally without Administrator rights.
- Docker Desktop is not installed. The Docker engine runs inside WSL2 Ubuntu as a systemd service with a localhost-only TCP endpoint for the Windows CLI (`DOCKER_HOST=tcp://localhost:2375`). The WSL distro is kept running during development; if it stops, restart it and start `docker.service`.
- This WSL-based engine is a local development workaround only. It is not an Azure claim and CI uses standard GitHub-hosted runners with a native Docker daemon.
- `make` on Windows should be run from Git Bash or use the equivalent `pwsh`/`uv` commands directly. CI runs on Ubuntu.
- Because several tools live outside the inherited machine PATH of already-running terminal sessions, new shells may need the user PATH refreshed. The user PATH was updated for future terminals.

## 3. Azure access and quota pre-flight - BLOCKED

Status: **not yet verified.**

Evidence at capture time: `az account show` returned "Not logged in (run az login)"; `azd auth login --check-status` returned "Not logged in".

Because no Azure account is authenticated on this workstation, none of the following Milestone 0.2 items can be confirmed yet:

- Subscription, credits or spending limit, tenant, and permissions to create resource groups and role assignments.
- Candidate region (`canadacentral` is the planned default; `canadaeast` is the fallback) support for Foundry, Azure AI Search, Azure SQL, Container Apps, Container Registry, Content Safety, Log Analytics, and Application Insights.
- Model quota for a small tool-calling chat model and an embedding model.
- Foundry Agent Service prompt-agent support and Azure AI Search tool availability in the chosen region.
- Azure AI Search tier and whether semantic ranker/agentic retrieval are available (free tier is region- and feature-limited).
- Azure AI Content Safety Prompt Shields availability and quota.
- Azure SQL free or low-cost tier with Microsoft Entra authentication.
- Budget amount, alert recipients, and cost thresholds.

**Fallback decision (per spec section 19):** proceed with the local core build (Milestone 1 onward) and keep every Azure-dependent feature clearly marked as blocked/unverified until access is granted. No Azure feature will be described as live, tested, or deployed without evidence captured in `docs/evidence/`.

**Next action when access is available:**

```pwsh
az login --use-device-code
az account show
pwsh -NoProfile -File scripts/preflight/check_azure.ps1
```

Then record the results here and in a new `docs/evidence/m0-azure-preflight.json`.

## 4. Verified local resources

- Docker engine reachable from the Windows CLI; `hello-world` ran successfully during setup.
- Ports planned for local development: 1433 (SQL Server), 8080 (BFF), 8091 (policy MCP), 8092 (ops API/MCP), 5173 (web dev server). No conflicts are expected; port checks are recorded in the evidence JSON when services are started.
- Network access to NuGet, PyPI, npm, GitHub, and Microsoft Learn is available.

## 5. Milestone 0 checklist

| Item | Status |
|---|---|
| Local tools verified and recorded | Done (this file + evidence JSON) |
| Azure subscription and quotas confirmed | **Blocked**: no Azure login on workstation |
| Budget and region chosen with rationale | Pending Azure login; candidate region `canadacentral` |
| Public repo exists with README, license, project board, pre-flight evidence | Done: https://github.com/zdonghe/library-operations-agent (milestones, labels, and tracking issues created; GitHub Project board not created because the installed `gh` token lacks the `project` scope - `gh project create` returned missing scope error) |
| No secrets committed | Verified by local Gitleaks scan (`docs/evidence/m5-gitleaks.log`); `.env` is ignored |

## 6. Later workstation setup observed during the build

- Downloaded Playwright Chromium for the E2E runs; `npx playwright install chromium` exited 0.
- Installed Gitleaks 8.30.1 user-locally for a real secret scan; local scan clean after excluding `.venv`, `node_modules`, and generated synthetic evidence via `.gitleaks.toml`.
- Azure authentication remained blocked throughout; `azd`/`az` live commands were not run.
