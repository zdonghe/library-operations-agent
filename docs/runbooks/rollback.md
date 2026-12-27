# Runbook: rollback

## Local Docker Compose
- Config/image rollback: `git checkout <previous-commit>` then `docker compose up -d --build`. Data volumes keep SQL and checkpoints; if incompatible schema changes exist, back up with `docker compose exec sqlserver ...` or reset synthetic state with `docker compose down -v` (data is synthetic; destructive).
- Roll back a single service: `docker compose up -d --no-deps --build <service>` after reverting code.
- If a bad revision is in agent-api, paused approvals remain in the `agent-checkpoints` volume; restarting the previous image resumes them because checkpoint schema is additive and includes `run_id`, `waiver_id`, `approval_id`, `idempotency_key`.

## Azure Container Apps (deployed and live-validated Dec 27, 2026; env torn down after evidence capture)
- `azd deploy` creates new revisions with image tag = git SHA (`AZURE_IMAGE_TAG`). Roll back by redeploying the previous commit through the deploy workflow, or route traffic to the previous revision:
  `az containerapp revision list -g <rg> -n <app> -o table` then `az containerapp revision activate ...` / set traffic weights to the prior revision.
- Database migrations: EF Core migrations in this PoC are forward-only. Before deploying a migration, capture a copy (`az sql db export`/bacpac or Azure backup) and verify rollback plan. Do not edit audit rows to undo; create compensating records via the Library Manager procedure.
- If an agent deployment causes unsafe behavior, scale agent-api to zero or remove external ingress first, then roll back image. No data writes happen without supervisor approval through the .NET service, so rollback of the BFF does not undo executed business actions; those remain in audit and require compensating entries.
- Teardown is the ultimate rollback: `azd down --purge --force` (see teardown runbook).
