# Runbook: local development stack (offline mode)

1. Prerequisites: Docker engine, Python 3.13 + uv, Node 24+ (npm), .NET 10 SDK for .NET tests. On this workstation see `docs/preflight.md` for the user-local tools and WSL Docker engine workaround.
2. `cp .env.example .env` (local-only SQL container placeholder password; never commit `.env`).
3. `docker compose up -d --build`; services: sqlserver (1433), policy-mcp (8091), ops-service (8092), agent-api (8080), web (5173). All ports bind 127.0.0.1.
4. Wait for `GET http://127.0.0.1:5173/health/ready` -> `{"status":"ready","mode":"offline",...}` and `GET http://127.0.0.1:8092/health/ready` -> Healthy.
5. Use console at http://127.0.0.1:5173. Demo role selector is simulated identity.
6. Tests:
   - `uv run pytest -q` (Python offline/unit; full-stack skipped unless env set)
   - `LOCAL_BASE_URL=http://127.0.0.1:5173 uv run pytest apps/agent-api/tests/integration/test_full_stack.py -q`
   - `dotnet test apps/ops-service/LibraryOps.sln` (Testcontainers SQL Server; requires Docker)
   - `(cd apps/web && npm ci && npm test && E2E_BASE_URL=http://127.0.0.1:5173 npx playwright test)`
7. Reset all synthetic state: `docker compose down -v && docker compose up -d` (recreates SQL database and checkpoints; seeds automatically via migrations on startup).
8. Logs: `docker compose logs -f agent-api ops-service policy-mcp web`.

Notes:
- Ops service applies EF migrations and synthetic seed data at startup in compose (`LibraryOps__MigrateOnStartup=true`, `SeedOnStartup=true`); Azure SQL uses the same mechanism after `pwsh -File scripts/azure/grant_sql_identity.ps1` grants `db_datareader`/`db_datawriter`/`db_ddladmin` to the container identity (the wrapper runs `scripts/azure/grant_sql_identity.sql` with persistent sqlcmd variable `containerIdentityName`).
- Agent API uses `POLICY_AS_OF_DATE`/`AGENT_AS_OF_DATE` (2026-12-25 in compose) so deterministic demos match the synthetic fines.
