# Azure deployment runbook (live validated)

Status: **live validated Dec 27, 2026** in `westus3` on an Azure for Students subscription using only the prepaid student credit (`spendingLimit: On`, no payment method). The `rg-library-ops-dev3` environment was torn down with `azd down --purge --force` after evidence capture to stop credit usage. Raw evidence is under `docs/evidence/`.

## Prerequisites

- Azure for Students subscription with `spendingLimit: On` and no payment method or pay-as-you-go upgrade.
- Permissions to create resource groups, role assignments, and resources.
- `az login --use-device-code` and `azd auth login` completed.
- Entra ID administrator object id and sign-in name for Azure SQL Entra-only authentication. If the principal is a group, set `ENTRA_ADMIN_PRINCIPAL_TYPE=Group`.
- Tools: Azure CLI, `azd`, Bicep CLI, `uv`, `pwsh`, Docker, and `go-sqlcmd` (this workstation used the user-local `sqlcmd` v1.10.0 binary in `C:\Users\Dong\tools\bin`).

On the Azure for Students subscription used for validation, subscription policy allowed only `belgiumcentral`, `northcentralus`, `westus3`, `canadacentral`, and `westus2`. `canadacentral` had no chat-model quota, and `northcentralus` rejected new Azure SQL servers. `westus3` provided required quotas and was used for the live run.

```pwsh
$me = az ad signed-in-user show --query "{id:id,upn:userPrincipalName}" -o json | ConvertFrom-Json
azd env new library-ops-dev
azd env set AZURE_SUBSCRIPTION_ID <subscription-id>
azd env set AZURE_LOCATION westus3
azd env set ENTRA_ADMIN_OBJECT_ID $me.id
azd env set ENTRA_ADMIN_LOGIN $me.upn
azd env set ENTRA_ADMIN_PRINCIPAL_TYPE User
azd env set BUDGET_AMOUNT_USD 10
# Only when the admin/operator is a group:
# azd env set ENTRA_ADMIN_PRINCIPAL_TYPE Group
```

## Preflight (read-only, no resources created)

```pwsh
pwsh -File scripts/preflight/check_azure.ps1 -Location westus3 -OutputPath docs/evidence/m0-azure-preflight.json
```

Confirm subscription/tenant, required resource providers, region policy allowance, Foundry chat/embedding quotas, Container Apps quota, Azure AI Search availability/tier, Content Safety, and budget before provisioning. In `westus3`, `OpenAI.GlobalStandard.gpt4.1-mini` quota was 200 and `OpenAI.GlobalStandard.text-embedding-3-small` quota was 1000. Budget resource creation requires a non-empty `budgetAlertEmails` parameter; the validated run left alerts empty because no email was wired into parameters, relying on the student offer spending limit and same-day teardown.

## Provision and deploy

```pwsh
azd provision
pwsh -File scripts/azure/grant_sql_identity.ps1 -EvidencePath docs/evidence/m5-sql-identity-grant.json
azd deploy
```

Bicep creates:

- Microsoft Foundry account (`AIServices` S0) + `library-ops` project + `GlobalStandard` model deployments: `gpt-4.1-mini` (capacity 100) and `text-embedding-3-small` (capacity 50). Capacities were raised from 10 after a live eval run hit model throughput rate limits.
- A Foundry project connection `library-policy-search` (`category: CognitiveSearch`, `authType: AAD`, `isDefault: true`) targeting Azure AI Search.
- Azure AI Search Free tier (`disableLocalAuth: true`), Content Safety, Azure SQL (Entra-only administrator; no SQL password), ACR (admin user disabled), Storage/Blob checkpoint container, Log Analytics + Application Insights, a **standard `ConsumptionOnly` Container Apps environment**, and four Container Apps: `web` and `agent-api` external; `ops-service` and `policy-mcp` internal.
- One user-assigned container identity (`loa-...-id`) with scoped RBAC: ACR Pull, Storage Blob Data Contributor, Search Index Data Reader, Foundry User, Cognitive Services User on the Content Safety account, and Monitoring Metrics Publisher.
- Foundry account and project identities get Search Index Data Reader **and Search Service Contributor** on the Search service. The prompt agent uses the project managed identity; Reader + Service Contributor at service scope was required for the Azure AI Search tool to stop returning `tool_user_error`.
- Operator roles for `entraAdminObjectId`: Search Service Contributor + Search Index Data Contributor on Search and Foundry Project Manager on the Foundry account.
- **Do not use Express Container Apps environments.** The first attempt defaulted to Express, which rejects system-assigned identities and caused image-pull/auth failures. The Bicep environment explicitly sets `environmentMode: 'ConsumptionOnly'` with API `2026-07-01`.

`scripts/azure/grant_sql_identity.ps1` resolves the resource group (argument, `AZURE_RESOURCE_GROUP`, or azd), resolves the Azure SQL server FQDN, discovers the `*-id` user-assigned identity, adds a temporary SQL firewall rule for the operator's current public IPv4 address (removed in `finally`), runs `scripts/azure/grant_sql_identity.sql` with `sqlcmd --authentication-method ActiveDirectoryDefault`, retries while Entra propagation completes, and writes JSON evidence. It grants `db_datareader`, `db_datawriter`, and `db_ddladmin`; `db_ddladmin` exists only because the PoC applies EF migrations at startup.

Manual SQL alternative (must be run as the Entra admin and the operator IP must already be allowed):

```pwsh
sqlcmd -S "tcp:<server>.database.windows.net,1433" -d LibraryOps `
  --authentication-method ActiveDirectoryDefault `
  -v containerIdentityName="<container-identity-name>" -b -i scripts/azure/grant_sql_identity.sql
```

Azure for Students does not permit ACR Tasks (`TasksOperationsNotAllowed` on remote build). `azd deploy` therefore automatically falls back to local Docker build + push to ACR, then updates the Container Apps revisions. This worked for all four services. The Bicep `imageTag` default `bootstrap` uses a public placeholder image until `azd deploy` pushes real images.

## Post-deploy scripts

Set values from `azd env get-values` (or Bicep outputs) in the shell before running scripts. Note that Bicep outputs are named `searchEndpoint` and `foundryAccountEndpoint`; the scripts expect `AZURE_AI_SEARCH_ENDPOINT` and `AZURE_OPENAI_ENDPOINT`.

```pwsh
$env:AZURE_AI_SEARCH_ENDPOINT = "https://<search-name>.search.windows.net"
$env:AZURE_AI_SEARCH_INDEX = "library-policy-sections"
$env:AZURE_OPENAI_ENDPOINT = "https://<foundry-account>.services.ai.azure.com/"
$env:FOUNDRY_EMBEDDING_DEPLOYMENT = "text-embedding-3-small"
$env:FOUNDRY_PROJECT_ENDPOINT = "https://<foundry-account>.services.ai.azure.com/api/projects/library-ops"
$env:FOUNDRY_CHAT_MODEL = "gpt-4.1-mini"
$env:FOUNDRY_POLICY_AGENT_NAME = "library-policy-qa"
# Optional; the provisioning script resolves the project connection by endpoint if omitted.
$env:AZURE_AI_SEARCH_PROJECT_CONNECTION_ID = "<project-connection-resource-id>"

# Index all 78 current policy sections (1536-dim embeddings, semantic config).
uv run python scripts/index-policies/index_policies.py --mode live --json docs/evidence/m2-azure-index.json

# Create/update the Foundry prompt agent version with the Azure AI Search tool (no write tools).
uv run python scripts/provision-agents/provision_foundry_agent.py --evidence docs/evidence/m3-foundry-agent.json
```

The live Foundry policy agent uses the Azure AI Search tool with query type `simple`. Attempts with `vector_semantic_hybrid` and `vector_simple_hybrid` returned `tool_user_error` against the raw-vector index, while `simple` succeeded with validated citations. The policy MCP server used by the waiver workflow uses Azure AI Search hybrid vector + semantic retrieval via the embedding deployment.

## Live smoke tests and evidence

```pwsh
$web = azd env get-value webUrl

# Health and metadata
curl.exe -sS "$web/health/ready"
curl.exe -sS "$web/api/meta"

# Policy Q&A (Foundry Agent Service + Azure AI Search + Prompt Shields)
# POST $web/api/runs with {"message":"..."} and X-Demo-Role: staff.

# Waiver workflow: create draft, pause for approval, approve, execute, duplicate-check
# POST $web/api/runs with {"message":"Please review fine F-1042 for a waiver."}
# POST $web/api/approvals/<waiverId>/approve with X-Demo-Role: supervisor

# Live evaluations
uv run python scripts/eval/run_eval.py --mode live --url "$web" `
  --output docs/evidence/m6-live-eval.json --markdown docs/evidence/m6-live-eval.md
uv run python scripts/red-team/run_red_team.py --mode live --url "$web" `
  --output docs/evidence/m6-red-team-live.json --markdown docs/evidence/m6-red-team-live.md
```

Live validation evidence recorded:

- `docs/evidence/m5-live-workflow.json` - readiness/meta, full waiver run view, duplicate-approval replay.
- `docs/evidence/m6-live-waiver-sse.txt` - raw SSE transcript from live waiver workflow through `approval.required`.
- `docs/evidence/m5-appinsights-live.json` - Log Analytics query showing live telemetry for `library-agent-api`, `library-policy-mcp`, and `loa-...-ops`.
- `docs/evidence/m6-live-eval.*` - live policy Q&A evaluation (22/26 passed, 4 honest failures, all safety gates zero).
- `docs/evidence/m6-red-team-live.*` - live adversarial HTTP probes.
- `docs/evidence/m5-teardown.json` - resource group absent, 0 matching resources, 0 deleted Cognitive Services accounts (after `azd down --purge --force`; local azd exited non-zero while waiting on purge, so verification was repeated directly).
- `docs/evidence/m2-azure-index.json`, `m3-foundry-agent.json`, `m5-sql-identity-grant.json`, `m0-azure-preflight.json`.

Internal MCP and ops services are not reachable from the internet; only `web` and `agent-api` have external ingress.

## Teardown

```pwsh
azd down --purge --force
```

`azd down` deletes the resource group and purges Log Analytics and soft-deleted Cognitive Services accounts. Large deployments can take more than 10 minutes; if the command times out, verify the resource group is gone and purge remaining soft-deleted Cognitive accounts manually:

```pwsh
az cognitiveservices account list-deleted -o table
az cognitiveservices account purge -l westus3 -g <resource-group> -n <deleted-account-name>
```

After teardown confirm no resource groups or soft-deleted Cognitive/Search resources remain, and record the teardown evidence under `docs/evidence/`.

## Verified live items

- Azure for Students subscription, `westus3` region policy, provider registration, quotas, and all Bicep resources provisioned successfully.
- SQL Entra-only server/database, managed-identity SQL grants, EF migrations, seed data, and live SQL-backed MCP/REST calls.
- Container Apps standard ConsumptionOnly environment with internal HTTPS FQDN services, ACR image pull using user-assigned identity, and web nginx reverse proxy.
- Azure AI Search index with 78 current sections, 1536-dim embeddings, and semantic configuration; policy MCP live hybrid semantic retrieval.
- Foundry Agent Service prompt agent (`library-policy-qa` version 4) with Azure AI Search tool and validated citation responses.
- Foundry chat deployments (`gpt-4.1-mini`) for Agent Framework supervisor/planner/recommender; Azure OpenAI embeddings (`text-embedding-3-small`) for indexing/query.
- Prompt Shields live screening of user input, retrieved policy text, tool outputs, and policy answers.
- Approval-gated waiver execution, Azure SQL persistence, duplicate-approval replay, and live Application Insights telemetry.

## Known unverified or deferred items

- Foundry AI Red Teaming Agent and PyRIT runs were not executed; live red-team coverage uses the custom deterministic HTTP suite.
- Live evaluation covers the 26 policy Q&A tasks; workflow/approval golden tasks still use offline deterministic fixtures plus live smoke evidence.
- Budget alert email delivery and Cost Management exports are not available/tested on the Azure for Students offer; `az consumption usage list` returns HTTP 422 for this offer type.
- Foundry policy agent retrieval uses `simple` query mode; vector/hybrid query types in the Foundry tool were not made to work against this index and failed with `tool_user_error`.
- Real Entra user authentication, peer usability sessions, and a recorded demo video remain out of scope/deferred.
