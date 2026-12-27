# Runbook: policy search failure or degraded retrieval

## Symptoms
- Policy MCP `/health` fails or returns 5xx/timeouts; policy Q&A shows "Policy search timed out. No answer was generated." or "Policy retrieval failed. No answer was generated."; waiver workflow stops with `run.failed` and no draft.
- Poor retrieval: citations missing, wrong section, or a query with no official current coverage. Offline QA should refuse with "Only official current policy may support a policy answer" / "I could not find a current library policy section..."; waiver recommender escalates with `INSUFFICIENT_POLICY_EVIDENCE` and missing section ids.

## Checks (local)
1. `docker compose ps policy-mcp` and `curl http://127.0.0.1:8091/health` -> JSON with mode, adapter, sections, asOfDate.
2. `docker compose logs policy-mcp --tail 100` (structured JSON logs include event/latency/topK/resultCount, not raw sensitive data).
3. Verify the corpus is present in the container: `docker compose exec policy-mcp python -c "from library_ops_common.corpus import load_corpus; from pathlib import Path; print(len(load_corpus(Path('/app/data/policies'))))"` (expect 87 non-adversarial sections: 78 current + 9 superseded; matches `docs/evidence/m2-policy-corpus.json`).
4. Rebuild/restart: `docker compose up -d --build policy-mcp`.

## Live Azure AI Search failure (live hybrid+semantic verified Dec 27, 2026)
- Check Container App replica health/logs and Azure AI Search resource status/quotas; verify managed identity has Search Index Data Reader on the index and network access if private endpoints are enabled.
- If semantic ranker is unavailable on the chosen tier/region, set `AZURE_SEARCH_USE_SEMANTIC=false` so the adapter performs hybrid BM25 + vector without semantic reranking; record this degradation and rerun retrieval evaluation.
- If index is missing/stale, rerun `scripts/index-policies/index_policies.py --mode live` (idempotent deterministic keys) and verify document count.
- If search is unavailable during a waiver workflow, the workflow fails safely before drafting; do not manually bypass evidence/policy citation requirements.

## Policy content and authority
- Never cite FAQ-NOTES-2026 (community) as authority; only official current sections are valid citations. Superseded policies (FIN-WAIVER-2024, HOURS-CLOSURE-2024) must not be returned under `status=current`; verify with the retrieval evaluation non-current leak metric.
- If a wrong citation is found, add it as a regression case to `data/eval/retrieval_queries.jsonl` or `golden_tasks.jsonl` and record the change in `data/eval/CHANGELOG.md`.
