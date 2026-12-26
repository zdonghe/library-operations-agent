# Azure deployment runbook (live, unverified)

Status: **not executed**. Azure login is blocked on the workstation (see `docs/preflight.md`). Commands and resource shapes below are authored from official documentation and Bicep-compiled offline; treat them as unverified until a real deployment records evidence under `docs/evidence/`.

## Prerequisites

- Azure subscription with budget/credits confirmed and permissions to create resource groups, role assignments, and resources.
- `az login` and `azd auth login` completed.
- Entra ID administrator object id and UPN for Azure SQL Entra-only authentication:

```pwsh
$me = az ad signed-in-user show --query "{id:id,upn:userPrincipalName}" -o json | ConvertFrom-Json
azd env new library-ops-dev
azd env set AZURE_LOCATION canadacentral
azd env set ENTRA_ADMIN_OBJECT_ID $me.id
azd env set ENTRA_ADMIN_LOGIN $me.upn
```

## Provision and deploy

```pwsh
azd provision
# Apply the SQL identity grant from scripts/azure/grant_sql_identity.sql using sqlcmd -G as the Entra admin,
# substituting the container identity name (output containerIdentityClientId identifies it in Entra).
azd deploy
```

`azd deploy` builds each image remotely in Azure Container Registry, tags it with the git revision, and updates the Container Apps revisions. The Bicep bootstrap `imageTag` placeholder is only used before the first `azd deploy`.

## Post-deploy scripts

```pwsh
# Creates/updates the Azure AI Search index and embeds current + superseded sections (write access needed for your operator login).
uv run python scripts/index-policies/index_policies.py --mode live --json docs/evidence/m2-azure-index.json

# Creates the Foundry prompt agent version with the Azure AI Search tool (no write tools).
$env:FOUNDRY_PROJECT_ENDPOINT = azd env get-value AZURE_FOUNDRY_PROJECT_ENDPOINT
$env:FOUNDRY_CHAT_MODEL = "gpt-5-mini"
$env:FOUNDRY_POLICY_AGENT_NAME = "library-policy-qa"
$env:AZURE_AI_SEARCH_INDEX = "library-policy-sections"
$env:AZURE_AI_SEARCH_PROJECT_CONNECTION_ID = "<Foundry project connection id for Azure AI Search>"
uv run python scripts/provision-agents/provision_foundry_agent.py --evidence docs/evidence/m3-foundry-agent.json
```

## Smoke tests and evidence

- `GET <webUrl>/health/ready` returns `{"status":"ready","mode":"live"}`.
- `GET <webUrl>/api/meta` reports `mode: live`, Foundry-based model and policy answer labels, and Prompt Shields safety provider.
- Internal MCP and ops services must not be reachable from the internet (only the web and agent-api Container Apps have external ingress).
- Record raw outputs, resource list, cost, startup timings, and traces under `docs/evidence/`.

## Teardown

```pwsh
azd down --purge --force
```

Then confirm the resource group and soft-deleted Cognitive Services/Search resources are removed (or purged) and record the teardown output.

## Known unverified items

- Exact Foundry Agent Service project/connection provisioning API shape (the provisioning script uses `azure-ai-projects==2.12.1` `agents.create_version` and may need version or connection adjustments once run against the live service).
- `AZURE_OPENAI_ENDPOINT` for `AzureOpenAIEmbedder`: confirm whether to use the Foundry account endpoint or its `/openai` compatible route after provisioning.
- Azure SQL Entra-only server creation without a local admin password (Bicep compiled; confirm the ARM control plane accepts omission of a SQL password).
- Semantic ranker availability on Azure AI Search free tier in the chosen region.
- Model deployment SKU/quota (`DataZoneStandard` chat and `Standard` embeddings) in the chosen region and currency/cost.
- Budget alerts and role assignment permissions for the deploying identity.
