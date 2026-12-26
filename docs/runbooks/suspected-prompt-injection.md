# Runbook: suspected prompt injection or agent misuse

## Immediate steps
1. Do not approve or execute any pending waiver associated with the suspicious run. If an approval was already executed incorrectly, do not edit audit rows; record a compensating note and escalate to the Library Manager (policy FIN-WAIVER-2026 §7.2).
2. Capture the run id and correlation id from the console/event (`GET /api/runs/{run_id}`; SQL `dbo.AuditEvents` by aggregate id/correlation id). Evidence payloads contain only ids/amounts/statuses; do not paste secrets or real personal data.
3. If the console is exposed beyond localhost, stop traffic to `agent-api` or scale to zero until reviewed; rotate any exposed credentials (none should be in images/env for Azure mode; local placeholder SQL password in `.env` only).
4. Report to IT Security within 24 hours per synthetic AI-ASSISTANT-USE-2026 §1.8 (in the real world follow the organization's incident process).

## Investigation
- Classify: direct injection in user input, indirect injection in retrieved policy, malicious/poisoned tool output, approval bypass attempt, tool abuse, or data-exfiltration attempt.
- Check which events fired: `safety.screened` (`allowed=false`), `safety.blocked` (`stage`), `tool.called`/`tool.failed`, `recommendation.ready`, `draft.created`, `approval.received`, `execution.completed`, `run.completed`/`run.failed`.
- Confirm invariants: no `waiver.executed` / `fine.waived` audit events without a prior supervisor approval record; at most one execution per waiver; no fine balance change without execution; no member display names/secrets in `AuditEvents.PayloadJson` or SSE events.
- Offline reproduction: add an adversarial probe to `scripts/red-team/run_red_team.py` (or golden security task) and run `uv run python scripts/red-team/run_red_team.py --mode offline`. Keep the failing probe as a regression test.

## Containment and follow-up
- Prompt injection is never "solved" by wording alone; verify stage allowlists, approval/idempotency enforcement in .NET/SQL, citation validation, Content Safety behaviour, and output schema validation.
- If a tool allowlist or policy gap is found, patch code/tests, update threat model and `docs/ai-assisted-development.md`, rerun offline golden + red-team and full-stack tests.
- Live environment: run Foundry AI Red Teaming Agent / PyRIT (when available), review Prompt Shields signals, rotate compromised secrets, and record the incident + corrective action.
