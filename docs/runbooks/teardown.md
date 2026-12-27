# Runbook: teardown

## Local Docker Compose
```pwsh
docker compose down          # stop/remove containers and network, keep SQL and checkpoint volumes
docker compose down -v       # also delete synthetic SQL data and checkpoint files (destructive; local only)
```
No cloud cost is incurred by the local stack. Check for leftover containers/volumes: `docker ps -a`, `docker volume ls`.

## Azure (verified Dec 27, 2026 on Azure for Students `westus3`)
```pwsh
azd down --purge --force
```
- Confirm the resource group is gone: `az group list --query "[?name=='<rg>']"` (or `az group exists -n <rg>`).
- `--purge` removes soft-deleted Log Analytics and Cognitive Services/Foundry resources that could otherwise keep billing or block name reuse. Confirm with `az cognitiveservices account list-deleted`; purge any remaining account with `az cognitiveservices account purge -l <region> -g <rg> -n <name>`. If `azd down` times out while deleting the resource group, verify deletion completes and purge remaining soft-deleted accounts manually.
- Record teardown evidence (resource group absent, soft-deleted accounts purged) under `docs/evidence/`.
- Actual Azure cost/credit consumption could not be exported on the Azure for Students offer (`az consumption usage list` returned HTTP 422); `spendingLimit: On` with no payment method prevents out-of-pocket charges.
- If any resource remains, delete explicitly (`az group delete --name <rg> --yes --no-wait`) and record the output.
- Container images in ACR disappear with the resource group; local Docker images can be removed with `docker image prune -f`/`docker system prune` only if no other projects rely on them.
