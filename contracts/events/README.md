# BFF event contract

The agent BFF streams text/event-stream frames on `POST /api/runs`:

```text
event: <event name>
data: {"event":"<event name>","run_id":"run-...","sequence":1,"occurred_at":"...","data":{...}}

```

- `sequence` is monotonically increasing per run starting at 1.
- Frame event name always matches `data.event`.
- The BFF OpenAPI document (`contracts/openapi/agent-api.openapi.json`) defines request/response models and the `text/event-stream` response on `/api/runs`; OpenAI schema types for REST payloads are generated into `apps/web/src/api/schema.d.ts`.

## Event names and payload summaries

| Event | Data fields (snake_case) |
|---|---|
| `run.started` | role, demo_identity, mode, model_label, safety_provider, as_of_date |
| `safety.screened` | stage (`user_input`, `retrieved_policy`, `policy_answer`), allowed, provider, categories |
| `safety.blocked` | stage, provider, categories, reason |
| `safety.degraded` | stage, provider?, effect |
| `route.selected` | route (`fine_waiver`, `policy_question`, `out_of_scope`), reason, confidence, by |
| `plan.created` | fine_id, evidence_tools, policy_queries, notes |
| `tool.called` | tool, server, stage, ok, latency_ms, arguments (sanitized summary) |
| `tool.failed` | tool, server, stage, error (safe), kind, latency_ms, arguments |
| `citation.validated` | count, citations (document_id, section, title, section_title, effective_date, citation_reference), validator |
| `citation.invalid` | citations (invalid references) |
| `recommendation.ready` | eligible, decision, reason_code, reason, proposed_amount, risk_flags, missing_information, rationale, citations |
| `draft.created` | waiver_id, approval_id, fine_id, requested_amount, status, draft_only, balance_changed |
| `approval.required` | waiver_id, approval_id, fine_id, requested_amount, status, reason_code, risk_flags, citations, message, tools_used |
| `approval.received` | waiver_id, approval_id, decision, actor, role, demo_identity, comment_provided |
| `execution.completed` | execution_id, waiver_id, approval_id, waiver_status, amount_waived, remaining_outstanding, fine_status, replayed, executed_by, executed_at |
| `run.completed` | status (`answered`, `refused`, `out_of_scope`, `no_action`, `blocked`, `executed`), message/answer, citations, tools_used, ... |
| `run.failed` | status `failed`, error (safe generic), message |

No raw prompts, hidden chain-of-thought, secrets, or member display names are emitted in SSE events. `ApprovalOutcome.events` uses the same event frames for approval/rejection calls.
