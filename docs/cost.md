# Cost

No Azure resources were created during this build because Azure authentication is blocked (`docs/preflight.md`). Measured Azure cost is therefore **$0** and no Azure invoice was produced. The local evidence run used only workstation CPU/disk.

## Measured local usage

| Observable | Value | Source |
|---|---|---|
| Azure spend | CA$0 / USD 0 (no resources provisioned) | no Azure subscription resources exist |
| Local stack | 5 Docker containers on workstation during evidence runs | `docs/evidence/m4-playwright-e2e.log`, `m5-full-stack-pytest.log` |
| Offline golden run | 88 tasks, local in-process latency p50/p95 recorded in `docs/evidence/m6-offline-eval.json` | local CPU only |
| Model/embedding API calls | 0 in offline mode (scripted/hashing emulators) | mode labels in evidence |
| Azure OpenAI / Foundry tokens | 0 | offline mode |

## Azure retail-estimate assumptions (NOT measured)

The following are planning assumptions only, to be replaced by actual `az consumption usage list` / Cost Management exports after `azd provision`. Prices were not queried because `az` is not authenticated. Treat any number here as a rough order of magnitude, not a quote.

| Resource | Configuration in `infra/main.bicep` | Cost driver | Order-of-magnitude idle/demo assumption |
|---|---|---|---|
| Foundry / Azure OpenAI | `AIServices` S0, `gpt-5-mini`-class chat deployment (10 capacity), `text-embedding-3-small` (10 capacity); DataZoneStandard chat SKU | per 1M input/output tokens and embedding tokens | a few dollars per demo day if chat/embedding calls are small; confirm model availability/pricing in region |
| Azure AI Search | free tier preferred, 1 replica/partition, semantic ranker `free` | free tier (limited); Basic tier if free lacks semantic/vector features in region | $0 if free tier works; otherwise Basic tier monthly fee applies |
| Azure AI Content Safety | S0, Prompt Shields calls per input | per 1K text records | under a dollar for a small eval run |
| Azure SQL Database | Basic (5 DTU), 1 database | monthly fixed + storage | roughly a few dollars per month |
| Container Registry | Basic | monthly fixed | roughly $0.17/day |
| Container Apps | 4 apps, min replicas 0 (agent-api min 1), 0.25-1 vCPU, 0.5-2 GiB | vCPU-second + GiB-second while running | cents to a few dollars per demo hour |
| Storage Account | Standard LRS, checkpoint blobs (tiny) | per GB/month + operations | cents |
| Log Analytics + Application Insights | PerGB2018, 30-day retention, telemetry only | per GB ingested | cents for demo volumes |
| Budget alert | Monthly USD 25 default parameter; only created if `budgetAlertEmails` is supplied | free | configure before provisioning |

## Cost-control choices already encoded

- Scale-to-zero for `web`, `policy-mcp`, and `ops-service`; `agent-api` minimum 1 to keep SSE/checkpoint UX predictable (cold start tradeoff).
- Basic/free SKUs for Search, SQL, ACR, Storage, Container Apps; max replicas 1.
- Single dev resource group; teardown command `azd down --purge --force`.
- Prompt budgets: max message 4000 chars, max 14 tool calls and 12 model calls per run, bounded token outputs in prompts, top-k <= 8 for policy search, approval expiry 72 h.

## Update procedure after Azure access is granted

1. `az account set` / `azd provision` with budget alert email configured; record budget id and thresholds.
2. Run the offline regression + live smoke tests.
3. Export actual daily costs: `az consumption usage list --start-date ... --end-date ...` and store under `docs/evidence/`.
4. Run `scripts/eval/run_eval.py --mode live` and record token usage per task from Foundry/OpenAI responses (`docs/evidence/m6-live-eval.json`).
5. Replace every estimate above with measured values and cite the raw export. Teardown with `azd down --purge --force` and record final cost.
