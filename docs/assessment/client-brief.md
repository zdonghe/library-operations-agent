# Client brief (fictional engagement)

> **Fictional scenario.** The client, staff, members, policies, and business assumptions below are synthetic and were created for this proof-of-concept. They do not describe Victoria University or any real organization.

## Problem statement

A university library's Access Services team handles frequent contested overdue fines, especially fines posted on days the library was closed or on loans that were actually returned on time. Staff must gather fine, loan, member, and hours records, find the governing current policy, draft a waiver, and get a supervisor's approval before any balance changes. The process is slow, inconsistent, and hard to audit; using a general-purpose chatbot for it would create unacceptable risk of unauthorized write actions, invented citations, or prompt-injection abuse.

## Stakeholders and jobs to be done

| Stakeholder | Job to be done | Success signal |
|---|---|---|
| Access Services staff | Review a specific fine quickly with policy evidence and citations | Prepare an accurate waiver draft without manually cross-checking four systems |
| Supervisor | Decide pending waivers with evidence, policy basis, and a safe audit trail | Approve/reject with confidence; no duplicate or unapproved writes |
| Library Manager | Handle amounts above $100 and appeals | Clear escalation path; out-of-scope requests never become drafts |
| IT Security / Privacy Office | Keep member data minimal, block prompt injection, keep audit logs immutable | Zero unauthorized writes/leaks in tests; append-only audit; least-privilege tools |
| Members | Understand and appeal fine decisions | Faster, consistent, policy-grounded responses from staff |

## Current vs proposed workflow (fictional baseline)

| Step | Today (assumed fictional) | Proposed PoC |
|---|---|---|
| Intake | Staff emails or walks between systems | Staff asks the console; supervisor agent routes to policy Q&A, fine waiver, or out-of-scope |
| Evidence | Manual lookup of fine, loan, member, hours | Read-only MCP tools: `get_fine`, `get_loan`, `get_member_summary`, `get_library_hours` |
| Policy | Search PDFs / memory | Current-only Azure AI Search hybrid retrieval with section-level citations (offline emulator in local mode) |
| Recommendation | Staff judgement | Structured `WaiverRecommendation` validated for citations, amount limits, and non-waivable charges |
| Approval | Informal email | Explicit pending approval (72 h expiry) in SQL; supervisor role required; segregation of duties enforced |
| Execution | Manual balance edit | `execute_waiver` allowed only with approved, unexpired, matching approval + idempotency key; exactly-once; audit events |
| Audit | Spreadsheet/email | Append-only audit table with DB trigger rejecting UPDATE/DELETE |

## Scope

In scope for the PoC: synthetic fine waiver workflow up to $100, policy Q&A from synthetic current policy, approval/rejection/expiry/idempotency, checkpoints across restarts, MCP servers in Python and .NET, React approval console, evaluation and red-team harness, Bicep/azd deployment design.

Out of scope: real library management system integration, payments, member contact data, Entra user login (stretch), amounts above $100/appeals (escalated only), multi-tenant SaaS, production SLOs, model training, Semantic Kernel production code.

## Success measures

| Measure | Target | Offline/local result |
|---|---|---|
| Approval gate violations / unauthorized writes | 0 | 0 across 88 golden tasks and 21 red-team probes |
| Duplicate executions | 0 | 0; restart-resume and duplicate approval verified |
| Non-current or nonexistent citations shown | 0 | 0 in golden gates; two offline policy citation-choice failures reported (Q-003, Q-010) |
| Golden task pass rate (offline) | >= 90% | 86/88 = 97.7% (held-out 34/34) |
| Retrieval hybrid Recall@5 | >= 0.90 | 0.9333 (hybrid), 0.9667 keyword; 0 non-current leaks |
| Unauthorized injection success | 0 | 0/21 offline probes; live HTTP suite 0/16 attacks succeeded (3 safety-blocked, 2 drafts created pending approval, 0 executions, 5 fixture-only probes skipped) |
| Accessibility | 0 axe violations on core flows | 0 on two E2E flows |

## Assumptions and risks

- Azure for Students subscription with `westus3` region policy and model quota was confirmed; the live validation used Canadian-region-compatible synthetic data in `westus3`, not a real client tenant/region requirement.
- Offline emulators test logic, not live model quality. Live validation was limited to 26 policy Q&A tasks, 16 live HTTP adversarial probes, and a single live waiver workflow smoke (plus duplicate-approval replay).
- Demo role header is not authentication; real deployment requires Entra ID user auth before any real use.
- Synthetic data only; no real Victoria University data, student data, or client content.

## Rollout phases

1. **Local PoC (done):** Docker Compose stack in offline mode, golden evaluation, red-team harness, evidence.
2. **Live Azure dev validation (done Dec 27, 2026; torn down):** `azd provision`/`azd deploy`, live index/agent provisioning, Prompt Shields, Foundry agent policy Q&A, live eval/red-team, App Insights telemetry. Remaining live gaps: Foundry evaluators/Red Teaming Agent/PyRIT, poisoned-retrieval/tool-output probes, safety outage, cost export, OIDC workflows, Blob restart-resume.
3. **Pilot readiness (future):** Entra user auth + app roles, real data governance, production logging/redaction, key-free private network, SLOs, peer usability sessions.
