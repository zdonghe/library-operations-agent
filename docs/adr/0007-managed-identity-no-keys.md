# ADR-0007: Managed identity and keyless authentication design

- Status: accepted (live-verified Dec 27, 2026 in `westus3`; env torn down after evidence capture)
- Date: 2026-12-26

## Context
Secrets in app settings, images, source, or deployment outputs create leak risk. The posting emphasizes Microsoft Azure/DevSecOps and enterprise delivery.

## Decision
- Azure: one user-assigned managed identity for containers; scoped RBAC assignments: ACR Pull, Storage Blob Data Contributor, Search Index Data Reader, Foundry User on the Foundry account, Cognitive Services User on the Content Safety account (Prompt Shields), Monitoring Metrics Publisher on Application Insights. Foundry account/project system identities get Search Index Data Reader for the policy agent's Azure AI Search tool (project connection `library-policy-search`, AAD auth). The Entra admin/operator identity receives Search Service Contributor + Search Index Data Contributor on Search and Foundry Project Manager on the Foundry account for indexing and agent provisioning. Azure SQL is created Entra-only with an Entra admin; container identity gets SQL access via `scripts/azure/grant_sql_identity.ps1` / `.sql` (no passwords; wrapper opens a temporary operator firewall rule, retries Entra propagation and removes the rule in `finally`).
- Azure OpenAI embeddings/chat/Content Safety/Search use Microsoft Entra tokens (`DefaultAzureCredential`/managed identity); no keys accepted by adapters. `AzureOpenAIEmbedder` uses the Foundry OpenAI-compatible `/openai/v1/` route (`ai.azure.com` audience) for `*.services.ai.azure.com` endpoints and `AsyncAzureOpenAI` for classic Azure OpenAI endpoints.
- Application Insights: `agent-api` and `policy-mcp` call `configure_observability` -> `configure_azure_monitor` when `APPLICATIONINSIGHTS_CONNECTION_STRING` is set; `ops-service` calls `AddOpenTelemetry().UseAzureMonitor` only when the connection string is configured. Offline/local runs start no exporter.
- Local compose: SQL Server container uses a local-only password in `.env` (gitignored); `.env.example` has an obvious placeholder. Local adapters target localhost services.
- Gitleaks config excludes dependency trees and generated evidence (all findings were false positives in `.venv`/synthetic fixture); `.env` is not committed.

## Consequences
- No secrets in git or images (Gitleaks clean locally).
- Role assignment IDs, API versions, managed-identity SQL grants, ACR pull, Foundry/Search tool auth, Prompt Shields auth, and App Insights export were live-verified in `westus3` (`docs/evidence/m5-live-deployment.json`, `m5-sql-identity-grant.json`, `m2-azure-index.json`, `m3-foundry-agent.json`, `m5-appinsights-live.json`). Foundry account/project identities also needed Search Service Contributor plus Search Index Data Reader on the Search service for the agent Search tool to succeed. Azure Blob checkpoint restart-resume was not live-tested.
