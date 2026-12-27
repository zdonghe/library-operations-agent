# Cost

## Out-of-pocket spend: none

Live validation ran Dec 27, 2026 on an **Azure for Students** subscription with:

- `quotaId: AzureForStudents_2018-01-01`
- `spendingLimit: On`
- no credit card or payment method added
- no pay-as-you-go upgrade

Usage draws from the prepaid student credit only. Out-of-pocket charges cannot be billed on this subscription configuration. The resource group was torn down with `azd down --purge --force` after evidence capture; `docs/evidence/m5-teardown.json` confirms the resource group is absent, 0 matching resources remain, and 0 deleted Cognitive Services accounts remain.

## Live environment resources

Deployed in `westus3` via Bicep/azd for the validation window:

| Resource | Configuration |
|---|---|
| Foundry / Azure OpenAI | `AIServices` S0; `GlobalStandard` `gpt-4.1-mini` capacity 100, `text-embedding-3-small` capacity 50; Foundry project + `library-policy-search` connection |
| Azure AI Search | Free tier, single replica/partition, semantic configuration |
| Azure AI Content Safety | S0 Prompt Shields calls |
| Azure SQL Database | Basic (5 DTU), single database; Entra-only admin |
| Container Registry | Basic; local Docker build/push fallback because ACR Tasks is not permitted on the student offer |
| Container Apps | 4 apps in standard `ConsumptionOnly` environment; min replicas 0 for web/policy/ops and 1 for agent-api |
| Storage Account | Standard LRS; checkpoint blobs |
| Log Analytics + Application Insights | Live OpenTelemetry export verified via Log Analytics query |
| Budget | `budgetAmountUsd` set to 10; alert email parameter left empty during validation; student spending limit is the actual hard protection |

## Measured evidence

- Live Azure resources were created, exercised, and deleted. Azure cost/usage export was **not measurable through CLI**: `az consumption usage list` returned HTTP 422 for this offer type, which Cost Management does not support.
- No invoice or out-of-pocket charge is expected under Azure for Students, `spendingLimit: On`, with no payment method.
- App Insights showed live telemetry during validation (see `docs/evidence/m5-appinsights-live.json` for request/dependency/trace counts).
- Local evidence runs use workstation CPU/disk only and no cloud spend.

## Cost controls used

- Student offer with hard spending limit and no payment instrument.
- Single dev resource group, free Search tier, Basic SQL, Basic ACR, Standard LRS storage, scale-to-zero on web/policy/ops (agent-api min 1 for SSE UX), max replicas 1.
- Prompt/tool/workflow budgets: max message 4000 chars, max 14 tool calls / 12 model calls per run, bounded outputs, top-k <= 8, approval expiry 72 hours.
- Teardown immediately after evidence capture. `azd down --purge --force` removes the resource group and purges soft-deleted Cognitive Services/Search resources.
- If a large teardown command times out, manually purge any remaining soft-deleted Cognitive Services accounts (`az cognitiveservices account list-deleted` / `purge`).

## Historical local estimate

The original local-only build had no Azure resources and therefore measured $0 Azure spend. The `docs/cost.md` estimates from that phase were planning assumptions only and were replaced by the live validation above.
