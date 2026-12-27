# ADR-0002: Restrict Foundry Agent Service scope to policy Q&A

- Status: accepted (live-verified Dec 27, 2026: prompt agent `library-policy-qa` v4 invoked with Azure AI Search tool; live env torn down after evidence capture)
- Date: 2026-12-26

## Context
Foundry Agent Service manages prompt/hosted agents and tools, but the approval boundary, balance mutation, idempotency, and audit must be deterministic and database-enforced. Mixing write authority into a hosted agent would make safety depend on prompt wording.

## Decision
Use Foundry Agent Service only for read-only policy Q&A via a prompt agent with an Azure AI Search tool and no write or ops tools. It returns JSON answers + citations; the BFF validates every citation against the committed current corpus and withholds uncited/invalid answers. Offline mode uses an extractive stub explicitly labelled "not Foundry Agent Service". The provisioning script (`scripts/provision-agents/provision_foundry_agent.py`) created version 4 of prompt agent `library-policy-qa` through `azure-ai-projects` 2.12.1 and was live-verified on Dec 27, 2026 (`docs/evidence/m3-foundry-agent.json`). The live Azure AI Search tool uses `simple` query mode; vector/hybrid query modes returned `tool_user_error` against this raw-vector index.

## Consequences
- Clear separation: hosted agent = grounded read-only answers; BFF + .NET service + SQL = workflow state and approvals.
- Live agent version, search-backed answers, and validated citations are evidenced (`m3-foundry-agent.json`, `m6-live-eval.json`). Foundry judge evaluators and Foundry AI Red Teaming Agent were not run.
- If prompt-agent support or AI Search tool differs in the selected region/SDK, fall back to documented supported Foundry path and record exact scope.

## Alternatives considered
- Hosted waiver agent with tools: violates least-privilege approval guarantees.
- No Foundry at all: misses a named posting requirement.
