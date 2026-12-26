# Azure deployment runbook (live, unverified)

Status: **not executed live**. Azure login is still blocked on this workstation (see `docs/preflight.md`). The Bicep, SQL grant wrapper, exporter wiring and provisioning helpers below compile and pass offline tests, but treat every live step as unverified until executed with real outputs recorded under `docs/evidence/`.

## Prerequisites

- Azure subscription with confirmed budget/credits and permissions to create resource groups, role assignments and resources.
- `az login` and `azd auth login` completed.
- Entra ID administrator object id and sign-in name for Azure SQL Entra-only authentication. If the principal is a group, set `ENTRA_ADMIN_PRINCIPAL_TYPE=Group`.
- Tools: Azure CLI, `azd`, Bicep CLI, `uv`, `pwsh`, and `go-sqlcmd` (`winget install --id Microsoft.Sqlcmd -e`).

```pwsh
$me = az ad signed-in-user show --query "{id:id,upn:userPrincipalName}" -o json | ConvertFrom-Json
azd env new library-ops-dev
azd env set AZURE_LOCATION canadacentral
azd env set ENTRA_ADMIN_OBJECT_ID $me.id
azd env set ENTRA_ADMIN_LOGIN $me.upn
# Only when the admin/operator is a group:
# azd env set ENTRA_ADMIN_PRINCIPAL_TYPE Group
```

## Preflight (read-only, no resources created)

```pwsh
pwsh -File scripts/preflight/check_azure.ps1 -Location canadacentral -OutputPath docs/evidence/m0-azure-preflight.json
```

Confirm subscription/tenant, required resource providers, Foundry chat/embedding quotas, Container Apps vCPU quota, Azure AI Search availability/tier, Content Safety and budget before provisioning.

## Provision and deploy

```pwsh
azd provision
pwsh -File scripts/azure/grant_sql_identity.ps1 -EvidencePath docs/evidence/m5-sql-identity-grant.json
azd deploy
```

Bicep creates:

- Microsoft Foundry account + `library-ops` project + chat and embedding model deployments.
- A Foundry project connection `library-policy-search` (`category: CognitiveSearch`, `authType: AAD`) targeting Azure AI Search; the policy prompt agent uses it without a manual portal step.
- Azure AI Search (Free preferred, `disableLocalAuth: true`), Content Safety, Azure SQL (Entra-only administrator; no SQL password), ACR (admin user disabled), Storage/Blob checkpoint container, Log Analytics + Application Insights, Container Apps environment and four apps (web + agent-api external; ops-service + policy-mcp internal).
- One user-assigned container identity with scoped RBAC: ACR Pull, Storage Blob Data Contributor, Search Index Data Reader, Foundry User, Cognitive Services User on the Content Safety account (Prompt Shields), Monitoring Metrics Publisher.
- Search Index Data Reader for the Foundry account and project identities (for the policy agent's Search tool).
- Operator/data-plane roles for `entraAdminObjectId`: Search Service Contributor + Search Index Data Contributor on the Search service, and Foundry Project Manager on the Foundry account.
- Optional monthly budget alerts when `budgetAlertEmails` is supplied (pass at deploy time or extend parameters; default `budgetAlertEmails` is empty).

`scripts/azure/grant_sql_identity.ps1` resolves the resource group (argument, `AZURE_RESOURCE_GROUP`, or azd), Azure SQL server, the `*-id` user-assigned identity and Entra login, adds a temporary Azure SQL firewall rule for the operator's current public IPv4 address (removed in `finally`), runs `scripts/azure/grant_sql_identity.sql` with `sqlcmd -G -U` and sqlcmd variable substitution, retries while Entra propagation completes, and writes JSON evidence when `-EvidencePath` is supplied. It grants `db_datareader`, `db_datawriter` and `db_ddladmin`; `db_ddladmin` exists only because the PoC applies EF migrations at startup. Pass `-SkipFirewallRule` or `-ClientIpAddress <ipv4>` to override firewall handling.

Manual SQL alternative (must be run as the Entra admin and the operator IP must already be allowed):

```pwsh
sqlcmd -S "tcp:<server>.database.windows.net,1433" -d LibraryOps -G -U <entra-admin-upn> `
  -v containerIdentityName="<container-identity-name>" -b -i scripts/azure/grant_sql_identity.sql
```

`azd deploy` builds each image remotely in Azure Container Registry, tags it with the git revision, and updates the Container Apps revisions. The Bicep bootstrap `imageTag` placeholder is only used before the first deploy.

## Post-deploy scripts

Set the values printed by `azd env get-values` (or the Bicep outputs) in the shell before running the scripts:

```pwsh
# Values shown here as placeholders; copy from `azd env get-values` after azd provision.
$env:AZURE_AI_SEARCH_ENDPOINT = "https://<search-output>.search.windows.net"
$env:AZURE_AI_SEARCH_INDEX = "library-policy-sections"
$env:AZURE_OPENAI_ENDPOINT = "https://<foundry-output>.services.ai.azure.com/"
$env:FOUNDRY_EMBEDDING_DEPLOYMENT = "text-embedding-3-small"
$env:FOUNDRY_PROJECT_ENDPOINT = "https://<foundry-output>.services.ai.azure.com/api/projects/library-ops"
$env:FOUNDRY_CHAT_MODEL = "gpt-5-mini"
$env:FOUNDRY_POLICY_AGENT_NAME = "library-policy-qa"

# Creates/updates the Azure AI Search index, embeds current + superseded sections, uploads documents.
# AzureOpenAIEmbedder detects Foundry *.services.ai.azure.com endpoints and uses the OpenAI-compatible
# /openai/v1/ route with the https://ai.azure.com/.default audience (legacy Azure OpenAI endpoints supported too).
uv run python scripts/index-policies/index_policies.py --mode live --json docs/evidence/m2-azure-index.json

# Creates/updates the Foundry prompt agent version with the Azure AI Search tool (no write tools).
# If AZURE_AI_SEARCH_PROJECT_CONNECTION_ID is unset, the script lists project connections and matches
# library-policy-search by AZURE_AI_SEARCH_ENDPOINT. Set the id explicitly only if multiple match.
uv run python scripts/provision-agents/provision_foundry_agent.py --evidence docs/evidence/m3-foundry-agent.json
```

## Smoke tests and evidence

- `GET <webUrl>/health/ready` returns `{"status":"ready","mode":"live"}`.
- `GET <webUrl>/api/meta` reports `mode: live`, Foundry-based model and policy answer labels, and Prompt Shields safety provider.
- Internal MCP and ops services must not be reachable from the internet (only web and agent-api Container Apps have external ingress).
- Query Application Insights in the portal or via `az monitor app-insights query --app <name> --analytics-query "union requests, dependencies, traces | where timestamp > ago(15m) | take 20"` and save the result to `docs/evidence/m5-appinsights-live.json`. Exporter wiring is present in both Python services (`configure_observability` -> `configure_azure_monitor` when `APPLICATIONINSIGHTS_CONNECTION_STRING` is set) and the .NET API (`AddOpenTelemetry().UseAzureMonitor` when the connection string is set); live ingestion is unverified until this check passes.
- Record raw outputs, resource list, cost, startup timings and traces under `docs/evidence/`.

## Teardown

```pwsh
azd down --purge --force
```

Confirm the resource group and soft-deleted Cognitive Services/Search resources are removed (or purged) and record the teardown output.

## Known unverified items

- Exact live Foundry Agent Service API shape/version (`agents.create_version` + `PromptAgentDefinition` + `AzureAISearchTool`) and the `projects/connections@2025-06-01` Bicep resource behavior and AAD connection auth.
- Foundry RBAC roles (`Foundry User`, `Foundry Project Manager`) and Search role assignments; confirm assignability and that least-privilege data actions are sufficient at runtime.
- Azure SQL Entra-only server creation without a SQL password, the temporary firewall rule + `sqlcmd -G -U` interactive auth flow, and Entra identity propagation timing.
- Semantic ranker availability on Azure AI Search Free tier in the chosen region.
- Model deployment SKU/quota (`DataZoneStandard` chat and `Standard` embeddings) and actual retail cost in the chosen region/currency.
- Live Application Insights telemetry arrival and budget alert delivery/permissions.
