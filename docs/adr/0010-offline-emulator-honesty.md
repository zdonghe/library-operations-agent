# ADR-0010: Offline deterministic emulators and explicit labelling vs live services

- Status: accepted
- Date: 2026-12-26

## Context
Offline/CI development must remain possible without Azure credentials, yet emulators must never be presented as the real cloud services. Blurring emulators with real services would violate the truthfulness guardrails.

## Decision
Provide deterministic offline implementations behind the same interfaces: `ScriptedChatClient` (Agent Framework chat client, not an LLM), `OfflinePolicyQa` (extractive stub, not Foundry), `OfflineInjectionDetector` (heuristic, not Content Safety), `LocalPolicyIndex` (BM25 + feature-hashing vector emulator + RRF, not Azure AI Search), in-memory fakes in unit/golden tests (not .NET/policy MCP; those are covered by real integration/E2E tests). Every UI badge, API meta field, event label, README line, and evidence file states the mode and adapter names. Live clients use official SDKs, Entra ID, and are marked unverified until run.

## Consequences
- High-confidence tests of workflow logic, guardrails, constraints, checkpoints, and UI/UX; reproducible golden/red-team numbers.
- Offline numbers cannot be presented as live Azure/Foundry/LLM quality. Live gates remain open and explicitly listed in `docs/limitations.md` and `docs/qualification-coverage.md`.
