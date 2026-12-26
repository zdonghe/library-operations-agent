# Runbook: teardown

## Local Docker Compose
```pwsh
docker compose down          # stop/remove containers and network, keep SQL and checkpoint volumes
docker compose down -v       # also delete synthetic SQL data and checkpoint files (destructive; local only)
```
No cloud cost is incurred by the local stack. Check for leftover containers/volumes: `docker ps -a`, `docker volume ls`.

## Azure (live, unverified until deployed)
```pwsh
azd down --purge --force
```
- Confirm the resource group is gone: `az group list --query "[?name=='<rg>']"`.
- `--purge` removes soft-deleted Cognitive Services/Foundry and Azure AI Search resources that could otherwise keep billing or block name reuse. Confirm with `az cognitiveservices account list-deleted` and `az search service list-deleted` (or portal).
- Check budget/cost exports for final spend and record under `docs/evidence/`.
- If any resource remains, delete explicitly (`az group delete --name <rg> --yes --no-wait`) and record the output.
- Container images in ACR disappear with the resource group; local Docker images can be removed with `docker image prune -f`/`docker system prune` only if no other projects rely on them.
