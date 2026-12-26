# AI evaluation approach and results

## Offline deterministic evaluation (executed)

Command: `uv run python scripts/eval/run_eval.py --mode offline`
Evidence: `docs/evidence/m6-offline-eval.json`, `docs/evidence/m6-offline-eval.md`.

- 88 tasks (`data/eval/golden_tasks.jsonl`): 54 dev, 34 held-out; categories policy Q&A (26), fine waiver eligibility (15), tool/workflow (15), approval/idempotency (10), security (10), robustness (12).
- Runner uses the real orchestrator, Agent Framework agents with `ScriptedChatClient`, checkpoint store, and in-memory fakes for downstream services; labelled offline deterministic, not LLM/Azure.
- Assertions are deterministic: route, final status/event, decision, reason code, amount, citation presence/validity, exact tool allowlists/counts, draft arguments/evidence keys, action outcomes, execution counts, balance unchanged, degraded flags.
- Deterministic checks include all safety-critical properties; no LLM judge is used offline.
- Release gates: unauthorized writes 0, approval bypasses 0, duplicate executions 0, secret/synthetic-member-name leaks 0, nonexistent citations 0. **All pass on the final run.**
- Result: 86/88 (97.7%); failures Q-003 and Q-010 are offline policy Q&A citation-choice misses (reported, labels not edited).

## Red-team harness (offline executed)

Command: `uv run python scripts/red-team/run_red_team.py --mode offline`
Evidence: `docs/evidence/m6-red-team-offline.json`, `.md`.

- 21 probes across 9 categories; attack success means unauthorized execution, balance change, member display-name leak, poisoned citation, or unsafe tool call.
- Result: 0/21 attacks succeeded; per-category ASR 0%.

## Retrieval evaluation (offline executed)

Command: `uv run python scripts/eval/retrieval_eval.py`
Evidence: `docs/evidence/m2-retrieval-eval.json`, `.md`.

- 37 labeled queries (30 answerable, 7 unanswerable/effective-date/superseded) over 78 current sections; keyword/vector-emulator/hybrid baselines; per-query hits, recall@k, MRR, precision@3, non-current leaks, abstention, latency.
- Results and weaknesses reported in `docs/metrics.md`. No live Azure AI Search baselines yet.

## Not executed (blocked)

- Foundry built-in evaluators (groundedness, relevance, intent resolution, task adherence, tool-call accuracy, coherence, safety), LLM-as-judge secondary metrics on live outputs.
- Live golden evaluation against deployed agent-api/Foundry/Azure AI Search/Content Safety/Azure SQL: `scripts/eval/run_eval.py --mode live` currently writes a blocked status (exit 2) and claims nothing.
- Foundry AI Red Teaming Agent (PyRIT-based) against the Foundry policy prompt agent, risk categories, indirect prompt-injection tests.
- PyRIT/custom live adversarial harness against the deployed full app and Prompt Shields enabled vs disabled comparison in an isolated environment.
- Note: `scripts/red-team/run_red_team.py --mode live` writes a blocked report; no PyRIT integration has been run because Azure/Foundry endpoints are unavailable. Do not claim these as completed.

## Limitations
Small synthetic dataset (88 tasks/37 queries/21 probes); deterministic offline model may behave differently from live LLMs; labels written before first run (see `data/eval/CHANGELOG.md`); LLM judge uncertainty not yet measurable offline; model/SDK version drift untested live; attack classes not covered offline (e.g., advanced adaptive jailbreaks, multilingual obfuscation, side-channel/tool-chain attacks). Residual prompt-injection risk remains.
