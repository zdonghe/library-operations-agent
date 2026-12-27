# Runbook: model outage, malformed output, or latency spike

## Symptoms
- `run.failed` with message about invalid structured output ("could not produce a valid evidence plan/recommendation"), model budget exceeded, or time limit exceeded.
- Live foundry unavailable: policy Q&A returns degraded refusal (`Foundry policy agent is unavailable right now`) with `degraded=true`; routing/planning calls may fail and the run fails safely with no draft.

## Behavior by design
- Every model output (route, plan, recommendation) is JSON-validated with Pydantic; on invalid output the orchestrator repairs at most once, then fails safely. No draft, no execution, no balance change on failure.
- Budgets: `MAX_MODEL_CALLS_PER_RUN` (12), `MAX_TOOL_CALLS_PER_RUN` (14), `MAX_WORKFLOW_SECONDS` (90), per-tool timeout 8 s with 1 retry, `MAX_MESSAGE_CHARS` (4000), event cap 250, rate limit 60 requests/60 s per client.
- No raw chain-of-thought or prompts are exposed; errors are generic safe strings with ids/statuses.

## Local recovery
1. Check `docker compose logs agent-api --tail 100`; confirm offline scripted model is expected (`/api/meta` shows `offline-scripted-emulator`). If unit tests fail on model validation, fix schema/handler or test double, not by weakening assertions silently.
2. Verify budgets in env if a run failed on budget; reset stack state if corrupted: `docker compose down -v && docker compose up -d`.
3. Golden eval regression: `uv run python scripts/eval/run_eval.py --mode offline`; robustness tasks R-003..R-011 cover timeouts, malformed outputs, budget.

## Live recovery (live Foundry chat verified Dec 27, 2026)
1. Verify Foundry/OpenAI deployment health, model deployment name/version, quota (429s), and managed identity RBAC (Foundry User on the Foundry account; Cognitive Services User on the Content Safety account; Search Index Data Reader for the policy agent).
2. Check Container App replicas and egress; inspect Application Insights requests/dependencies/traces once live export is verified (exporters wired, gated on `APPLICATIONINSIGHTS_CONNECTION_STRING`).
3. If model latency spikes, keep write flows fail-closed; reduce concurrent load, raise min replicas temporarily, or queue heavy evaluation jobs outside peak.
4. If switching model deployment, update `FOUNDRY_CHAT_MODEL` and rerun golden live evaluation + record deployment name/version in evidence; do not claim prior metrics apply.
5. Rollback via `docs/runbooks/rollback.md`.
