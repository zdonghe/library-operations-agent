# Retrieval query set changelog

The labeled retrieval set is used for development and reporting of offline retrieval baselines (Milestone 2) and as the retrieval slice for golden evaluation tasks (Milestone 6).

## 2026-12-26 - v1 initial set (37 queries)

- 30 answerable policy Q&A queries with expected section references across all eight current policy documents.
- 6 unanswerable queries (out of scope, superseded-only content) and 1 effective-date exclusion query (effective_on 2026-01-15).
- Labels were written from the synthetic corpus before the first baseline run. Any later label change must be recorded here with the before/after result that motivated it.

## 2026-12-26 - golden task set v1 (88 tasks)

- Generated deterministically by `scripts/eval/build_golden_dataset.py` into `data/eval/golden_tasks.jsonl`.
- Categories: policy Q&A 26 (22 answerable + 3 unanswerable/effective-date/community-authority + 1 heldout FAQ), fine waiver eligibility 15, tool selection/workflow 15, approval/idempotency 10, security 10, robustness 12.
- Splits: 54 dev, 34 held-out. No labels changed after the first offline run. First offline run: 86/88 passed; Q-003 and Q-010 failed on retrieval citation choice and are reported as failures without editing the labels.
