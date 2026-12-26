# ADR-0004: Approval and idempotency state live in Azure SQL and the .NET domain service

- Status: accepted
- Date: 2026-12-26

## Context
A model must never be able to authorize a write. Approvals, expiry, idempotency, and audit must survive restarts, retries, and concurrent requests.

## Decision
Approval state transitions (`Pending -> Approved/Rejected/Expired`, `Waiver PendingApproval -> Approved/Rejected/Executed/Expired`) are domain methods in `LibraryOps.Domain`, coordinated by `FineWaiverService`, persisted by EF Core to SQL Server/Azure SQL. Database constraints enforce uniqueness and validity: filtered unique active waiver per fine, unique approval per waiver, unique execution per waiver, unique idempotency key, check constraints for amounts/status consistency, rowversion optimistic concurrency, and an append-only audit trigger. Create-draft is a separate tool from execute; execution requires matching Approved unexpired approval + idempotency key; repeated execution returns the recorded result; retries use the same key stored in the checkpoint before execution. SQL auth is Entra-only in Bicep; local compose uses a local-only container password.

## Consequences
- Concurrency tests (2 simultaneous approvals/executions) and duplicate/replay/restart tests pass against SQL Server.
- Runtime identity needs db_ddladmin because migrations run on startup in the PoC; production should separate deployment identity.
- Segregation of duties rejects creator == approver.
