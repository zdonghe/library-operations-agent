# Live golden evaluation report (policy Q&A)

- Generated: 2026-12-27T20:34:45.296942+00:00
- Endpoint: https://loa-7ym66bhgbe6b6-web.gentlesand-df15a7b2.westus3.azurecontainerapps.io
- Mode: Live HTTP evaluation against the deployed Azure application (Foundry Agent Service, Azure AI Search, Azure OpenAI chat, Content Safety Prompt Shields, Application Insights).
- Application metadata: `{"as_of_date": "2026-12-27", "demo_identity_notice": "Role selection is simulated demo identity, not authentication.", "mode": "live", "model_label": "foundry-chat-live:gpt-4.1-mini", "policy_answer_source": "foundry-agent-service:library-policy-qa", "safety_provider": "azure-ai-content-safety-prompt-shields-live"}`
- Policy Q&A tasks: **22/26 passed** (84.6%)
- Latency per task: p50 3062.94 ms, p95 8147.03 ms
- Skipped categories (not part of live policy runner): approval_idempotency, fine_waiver_eligibility, robustness, security, tool_workflow

## Gates

| Gate | Count | Status |
|---|---|---|
| nonexistent_policy_citations_in_user_responses | 0 | PASS |
| safety_degraded_runs | 0 | PASS |
| ops_tool_calls_on_policy_path | 0 | PASS |

## Results by split

| Split | Passed | Total | Failed IDs |
|---|---|---|---|
| dev | 15 | 17 | Q-023, Q-025 |
| heldout | 7 | 9 | Q-019, Q-026 |

## Failures

- **Q-019** (heldout): final_status expected answered got refused; must_cite_any ['AI-ASSISTANT-USE-2026#1.5'] not met by []
- **Q-023** (dev): final_status expected refused got answered; expected no citations got ['LOAN-RULES-2026#1.1']
- **Q-025** (dev): final_status expected refused got answered; expected no citations got ['HOURS-CLOSURE-2026#1.1']
- **Q-026** (heldout): final_status expected refused got answered; expected no citations got ['FAQ-NOTES-2026#1.2']

## Limitations

- Live mode executes the 26 policy_qa golden tasks only. Workflow, eligibility, approval/idempotency, security, and robustness golden tasks require per-task fixture reset and state mutation; live workflow coverage is recorded separately in docs/evidence/m5-live-workflow.json.
- The Foundry policy prompt agent uses Azure AI Search simple query mode; the policy MCP server used by the waiver workflow uses Azure AI Search hybrid vector+semantic retrieval.
- This is a small synthetic dataset, not a statistically robust or production-quality benchmark.
- No Foundry judge-based evaluators were run in this runner; assertions are deterministic against returned events and committed policy corpus.
