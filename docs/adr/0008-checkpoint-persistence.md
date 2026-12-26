# ADR-0008: Durable workflow checkpoints at approval boundaries

- Status: accepted (local file store verified; Azure Blob path unverified)
- Date: 2026-12-26

## Context
Approvals can wait up to 72 hours; the BFF may restart or scale. Keeping paused state only in memory would lose pending cases or allow duplicate execution on retry.

## Decision
Persist a `Checkpoint` record (run id, status, route, fine/waiver/approval ids, idempotency key generated at draft time, recommendation, citations, execution result, recent events) at: run start, `awaiting_approval` before emitting `approval.required`, `approved_pending_execution` before calling execute, and terminal states. Offline/local uses atomic JSON files in a Docker named volume (`FileCheckpointStore`); tests use in-memory store; live design uses `BlobCheckpointStore` with Azure Blob and DefaultAzureCredential. Resume looks up the checkpoint by waiver id (not process memory) and reuses the same idempotency key; completed duplicate approvals return stored execution with `replayed: true` and no new events.

## Consequences
- Real container restart-resume verified: `docs/evidence/m5-restart-resume.json` (2.34 s restart wait, one execution, audit order 7 events).
- Azure Blob path is unverified; live mode without storage URL warns and falls back to local files (not shared across replicas).
