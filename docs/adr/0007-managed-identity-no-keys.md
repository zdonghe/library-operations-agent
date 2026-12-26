# ADR-0007: Managed identity and keyless authentication design

- Status: accepted (Azure deployment unverified)
- Date: 2026-12-26

## Context
Secrets in app settings, images, source, or deployment outputs create leak risk. The posting emphasizes Microsoft Azure/DevSecOps and enterprise delivery.

## Decision
- Azure: one user-assigned managed identity for containers; scoped RBAC assignments for ACR pull, Storage Blob Data Contributor, Search Index Data Reader, Azure AI Developer and Cognitive Services OpenAI Contributor on Foundry, Monitoring Metrics Publisher on Application Insights. Foundry account/project system identities get Search Index Data Reader for the policy agent. Azure SQL is created Entra-only with an Entra admin; container identity gets SQL access via `scripts/azure/grant_sql_identity.sql` (no passwords).
- Azure OpenAI embeddings/chat/Content Safety/Search use Microsoft Entra tokens (`DefaultAzureCredential`/managed identity); no keys accepted by adapters.
- Local compose: SQL Server container uses a local-only password in `.env` (gitignored); `.env.example` has an obvious placeholder. Local adapters target localhost services.
- Gitleaks config excludes dependency trees and generated evidence (all findings were false positives in `.venv`/synthetic fixture); `.env` is not committed.

## Consequences
- No secrets in git or images (Gitleaks clean locally).
- Role assignment IDs/API versions and managed identity behavior with Azure SQL/Foundry must be validated when Azure login is available; may require adjustment.
