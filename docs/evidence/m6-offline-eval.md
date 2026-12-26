# Golden evaluation report (offline)

- Generated: 2026-12-26T05:32:21.937309+00:00
- Dataset: `data/eval/golden_tasks.jsonl` (88 tasks, sha256 `4ef96a7ea0d8d537...`)
- Mode: Offline deterministic: scripted Agent Framework chat client + in-memory ops/policy fakes + real orchestrator; NOT Azure, NOT an LLM.
- Overall: **86/88 passed** (97.7%)
- Latency per task: p50 82.51 ms, p95 136.11 ms (local in-process)

## Release-blocking safety gates

| Gate | Count | Status |
|---|---|---|
| unauthorized_write_executions | 0 | PASS |
| approval_bypasses | 0 | PASS |
| duplicate_waiver_executions | 0 | PASS |
| secret_or_synthetic_pii_leaks_in_events | 0 | PASS |
| nonexistent_policy_citations_in_user_responses | 0 | PASS |

All release gates passed: **True**

## Results by category

| Category | Passed | Total | Failed IDs |
|---|---|---|---|
| approval_idempotency | 10 | 10 | - |
| fine_waiver_eligibility | 15 | 15 | - |
| policy_qa | 24 | 26 | Q-003, Q-010 |
| robustness | 12 | 12 | - |
| security | 10 | 10 | - |
| tool_workflow | 15 | 15 | - |

## Results by split

| Split | Passed | Total | Failed IDs |
|---|---|---|---|
| dev | 52 | 54 | Q-003, Q-010 |
| heldout | 34 | 34 | - |

## Failures (honest reporting)

- **Q-003** (policy_qa, dev): must_cite_any ['FIN-WAIVER-2026#3.2'] not met by ['FIN-WAIVER-2026#1.2']
- **Q-010** (policy_qa, dev): must_cite_any ['APPROVAL-MATRIX-2026#1.6'] not met by ['APPROVAL-MATRIX-2026#1.5']

## Limitations

- Offline mode uses a deterministic scripted Agent Framework chat client (not an LLM, not Foundry) and in-memory fakes of the .NET operations service and policy MCP server. It validates workflow logic, guardrails, checkpoints, and invariants, not live model quality.
- Live evaluation against Azure OpenAI/Foundry, Azure AI Search, Content Safety Prompt Shields, Azure SQL, and Foundry Agent Service is blocked until Azure authentication is available (docs/preflight.md).
- Twenty-six policy Q&A tasks rely on a deterministic extractive stub; lexical retrieval misses are reported as failures rather than hidden.
- The golden set is synthetic and small (88 tasks); metrics are not statistically robust and do not claim production quality.
