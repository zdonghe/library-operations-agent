# Retrieval evaluation (offline-local-emulator (NOT Azure AI Search, NOT a semantic embedding model))

- Corpus: 78 current sections across 8 current documents (9 superseded sections present but filtered).
- Index/adapter: `local-hashing-emulator-384`, top_k=5, as_of=2026-12-25.
- Queries file: `data/eval/retrieval_queries.jsonl`.

| Mode | Queries | Recall@1 | Recall@3 | Recall@5 | MRR | Precision@3 | Non-current leaks | Unanswerable abstention | p50 ms | p95 ms |
|---|---|---|---|---|---|---|---|---|---|---|
| keyword | 37 (30 answerable, 7 unanswerable) | 0.7 | 0.95 | 0.9667 | 0.85 | 0.3444 | 0 | 0.0 (0/7) | 0.147 | 0.23 |
| vector | 37 (30 answerable, 7 unanswerable) | 0.7 | 0.8667 | 0.9333 | 0.815 | 0.3222 | 0 | 0.0 (0/7) | 5.442 | 5.684 |
| hybrid | 37 (30 answerable, 7 unanswerable) | 0.75 | 0.8833 | 0.9333 | 0.8583 | 0.3222 | 0 | 0.0 (0/7) | 5.656 | 6.219 |

- keyword failed queries (no expected section in top_k): R11
- vector failed queries (no expected section in top_k): R22, R27
- hybrid failed queries (no expected section in top_k): R11, R27

The offline vector mode uses a deterministic feature-hashing emulator, not a semantic embedding model or Azure AI Search. Latency is local in-process retrieval time only and is not an Azure latency claim.
