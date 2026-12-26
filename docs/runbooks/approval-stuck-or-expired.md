# Runbook: approval stuck, expired, or duplicate

## Symptom: approval appears stuck / can't approve
1. Check the approval in SQL (`GET /api/approvals/{approvalId}` or `GET /api/waivers/{waiverId}`): status `Pending`, `Expired`, `Approved`, `Rejected`.
2. Pending approvals expire 72 hours after draft creation (or configured `LibraryOps__ApprovalTtlHours`). Expired pending approvals are excluded from `GET /api/approvals?status=Pending`; approving/rejecting/executing them returns 409 `approval_expired` and lazily persists Expired with audit events. Create a new waiver draft for the fine after expiry.
3. Duplicate active waiver: only one pending/approved waiver is allowed per fine (`UX_Waivers_ActiveFine`). If a previous draft was rejected/expired, a new draft is allowed; if pending/approved, decide or wait for expiry first.
4. Segregation of duties: the identity that created the waiver (for MCP drafts this is `agent-worker`) cannot approve it. Supervisors use demo actor `supervisor-demo-1`; if a request was created by `supervisor-demo-1` in tests, another supervisor identity is needed.
5. BFF checkpoint missing for a waiver (e.g., volume lost): pending approval still exists in SQL but auto-resume cannot run; a supervisor can approve/reject through .NET REST, and execution must be performed through the internal execute path with the waiver id/approval id/idempotency key. Prefer recreating state cleanly in the synthetic PoC; do not bypass approval.

## Symptom: approval succeeded but execution failed
- The checkpoint remains `approved_pending_execution` on transient tool failure. Re-submit the same approve request; it reuses the stored idempotency key. The .NET service returns the existing execution with `replayed=true` if it already executed, or executes once if it had not.
- If the .NET service reports 409 `approval_expired` or `approval_required`, the approval expired or is not approved; the checkpoint is marked failed and no balance changed. Create a new waiver draft after expiry.
- If the BFF returns 409/400/403 Problem Details, the UI shows the `detail`; logs contain only ids/statuses, never raw prompts.

## Duplicate approval / retry
- Safe: execution is idempotent per waiver and per idempotency key. A duplicate approval returns the recorded execution with `replayed=true`, no new events and no second audit event.

## Verify invariants directly
```sql
SELECT Id, FineId, Status, ApprovalId, RequestedAmount FROM dbo.Waivers WHERE Id = 'W-...';
SELECT Id, WaiverId, Status, ExpiresAt, DecidedBy, DecidedAt FROM dbo.Approvals WHERE WaiverId = 'W-...';
SELECT Id, WaiverId, ApprovalId, IdempotencyKey, Amount FROM dbo.WaiverExecutions WHERE WaiverId = 'W-...';
SELECT Id, AggregateType, AggregateId, EventType, Actor, OccurredAt FROM dbo.AuditEvents WHERE AggregateId IN ('W-...','A-...') ORDER BY Id;
```
Expect at most one execution row per waiver, one approval per waiver, and ordered audit events ending with `waiver.executed`, `fine.waived`, `execution.recorded` on success.
