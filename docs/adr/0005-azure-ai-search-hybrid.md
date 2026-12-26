# ADR-0005: Azure AI Search hybrid retrieval with current/effective filters; local emulator offline

- Status: accepted (Azure Search live adapter unverified)
- Date: 2026-12-26

## Context
Policy answers must be grounded in current, effective official sections; superseded and low-authority FAQ notes must not be presented as current policy. Azure access is blocked, but development/CI still need deterministic retrieval tests and evaluation.

## Decision
Index section-level chunks with metadata (chunk id, document id, title, section, effective date, status, authority, source type, text, vector, citation reference). Default live query is hybrid (BM25 + vector + semantic ranker where supported) with `status eq 'current'` and `effective_date le as_of` filters. Azure keys sanitize `#`/`.` from chunk ids; canonical citation reference kept in a separate field. Offline CI/eval uses `LocalPolicyIndex` (Okapi BM25 + deterministic feature-hashing embedding emulator + reciprocal rank fusion), always labelled as an emulator. The offline policy Q&A stub prefers official current hits and refuses if no official current section supports the answer.

## Consequences
- 78 current sections across 8 documents; 37-query evaluation: hybrid Recall@5 0.9333 / MRR 0.8583, keyword 0.9667 / 0.85; no non-current leaks; abstention 0/7 is an acknowledged weakness.
- Azure AI Search adapter/provisioning/SKU choice and semantic ranker availability are unverified until Azure login.
