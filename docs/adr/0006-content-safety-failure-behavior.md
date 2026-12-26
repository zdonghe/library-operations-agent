# ADR-0006: Content Safety failure behavior - fail closed for writes, degrade read-only Q&A

- Status: accepted
- Date: 2026-12-26

## Context
Prompt Shields / Content Safety is a control against direct and indirect prompt injection. If the safety service is unavailable, the system must not silently assume inputs are safe. However, a safety outage should not necessarily block a read-only policy question that has no write authority.

## Decision
- Screen user input, retrieved policy documents, tool outputs, and policy answers (offline heuristic detector; live `AzureContentSafetyPromptShields` using Entra ID).
- On detected attack: emit `safety.blocked`; for user input block before routing/tools; for retrieved policy/tool output stop before draft; for policy answers withhold answer and citations.
- If safety is unavailable or errors/times out: **fail closed for the fine-waiver write workflow** before any write tool; for **policy Q&A**, continue in degraded mode with explicit `safety.degraded` event and `safety_degraded/degraded` flags in responses/UI notice.
- Offline detector is labelled `offline-heuristic-emulator (not Azure AI Content Safety)`.

## Consequences
- Golden R-009 fails closed for waiver; R-010 degrades read-only; red-team RT-21 succeeds zero times.
- Live Prompt Shields call semantics and on/off comparison remain unverified (Azure blocked). Offline heuristics are not a complete defence.
