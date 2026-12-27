# Runbook: Content Safety / Prompt Shields unavailable

## Expected behavior (implemented and tested)
- **Fine waiver write workflow:** fails closed. If user input screening is unavailable, routing runs but `fine_waiver` is stopped before any tool call; if screening fails after tool calls (tool output/retrieved policy), the workflow stops before `create_waiver_draft` or execution. Events: `safety.degraded` then `run.failed` with a safe message; no balance change. Golden task R-009 passes.
- **Read-only policy Q&A:** degrades gracefully. Emits `safety.degraded` (`stage: user_input` and/or `policy_answer`), continues with validated citations, and marks the response/UI with "Safety screening was unavailable... degraded mode" and `degraded`/`safety_degraded` flags. Golden R-010 passes.
- Offline detector is always available; outage behavior is verified with the `UnavailableSafety` test double.

## Live response (live Prompt Shields verified Dec 27, 2026; outage path not induced live)
1. Check `AZURE_CONTENT_SAFETY_ENDPOINT` and Content Safety resource status/quota; verify container identity has permission (Cognitive Services User on the Content Safety account) and network path.
2. Check `docker compose logs agent-api`/Container Apps logs for `safety` timestamps and `safety.degraded` events (never raw member data).
3. During an outage: allow read-only policy answers with the degraded label visible to staff; block waiver flows by design. Do not set a bypass flag to force write workflows; escalate to manual Access Services procedure.
4. After recovery, confirm a fine-waiver probe emits `safety.screened allowed=true` and then continue. Re-run red-team offline and live Prompt Shields tests; record results.
5. Content Safety false positives: the UI should block and explain; staff can use the manual policy/approval process. Do not disable safety globally for a single case.
