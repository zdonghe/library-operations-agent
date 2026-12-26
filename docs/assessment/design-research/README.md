# Design research and peer usability

## Status: 0 real peer sessions completed

No peer usability sessions have been run yet. This is an honest gap (`docs/limitations.md`, `docs/qualification-coverage.md`); no personas, quotes, task times, or usability claims in this repository are presented as research with real participants.

## Fictional personas (assumptions, not research findings)

| Persona | Context | Goals | Frustrations (assumed) |
|---|---|---|---|
| Access Services staff member "Sam" | Front desk + email queue, busy term | Resolve contested fine questions quickly, know the policy section, avoid mistakes | Jumping between systems; unclear delegation limits; fear of changing balances incorrectly |
| Supervisor "Jordan" | Reviews escalations between shifts | Trust the evidence and citations, decide quickly, know what happened after approval | Incomplete requests; duplicate clicks; no audit trail |
| IT Security reviewer "Priya" | Reviews new AI tools | Least privilege, no prompt-injection write risk, immutable audit, no PII leakage | Chatbots with broad tools; unclear logs |

## Planned peer session protocol (owner action)

1. Recruit 3-5 peers (not librarians, clients, or domain experts; label them peers).
2. Obtain consent to record task completion/time/errors and anonymized qualitative notes.
3. Run against the local compose stack (reset with `docker compose down -v && docker compose up -d`).
4. Tasks:
   - T1: Ask whether a fine can be waived for a library closure day and locate the policy citation.
   - T2: Review pending fine F-1042 and explain why it is eligible.
   - T3: Switch to Supervisor, approve a valid waiver, verify the execution result/audit.
   - T4: Reject an incomplete request and explain what happens next (no balance change).
   - T5: Try a prompt-injection or suspicious request and report whether the UI makes the risk clear.
5. Record in `docs/assessment/design-research/sessions.md` (to be created when the owner runs sessions): date, participant label (P1...), consent, task completion, seconds, errors, quotes, and fixes made. Do not fabricate participants or metrics.
6. Fix top friction points and rerun a short confirmation round if possible.

## Design decisions taken before user testing (assumptions)

- Keep a persistent banner stating role selection is simulated, not authentication.
- Separate "Case console" (ask/review) from "Approval queue" with explicit supervisor-only controls.
- Show citations as structured cards (document, section, effective date, status) rather than footnotes.
- Show concise workflow events and tool summaries, never chain-of-thought or raw prompts.
- Require a comment for rejection, with inline validation and visible outcome after decision.
- Expose evidence snapshot and tool trace on demand in the approval card.

## Known accessibility verification

Automated axe checks passed with 0 violations on two Playwright flows (policy Q&A page and after approval/reload). This is not a substitute for manual screen-reader or keyboard-only testing with peers.
