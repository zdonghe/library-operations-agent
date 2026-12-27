# ADR-0001: Microsoft Agent Framework as the primary orchestration framework

- Status: accepted
- Date: 2026-12-26

## Context
The IBM posting names Microsoft Agent Framework, Semantic Kernel, and Foundry Agent Service. The candidate had no prior framework code. Semantic Kernel is the predecessor that Agent Framework unifies with AutoGen, adding workflows, session state, type safety, middleware, and telemetry. The project needs explicit control over approval-gated steps, budget limits, and testable structured outputs.

## Decision
Use Microsoft Agent Framework (`agent-framework-core` 1.29.0 Python) as the primary agent/orchestration framework. Supervisor routing, waiver planning, and recommendation run through Agent Framework `Agent` instances. Offline tests use a deterministic `ScriptedChatClient` subclass of `BaseChatClient`; live mode wires `FoundryChatClient`. The waiver workflow is an explicit checkpointed graph implemented in `orchestrator.py`, which the spec permits ("Agent Framework workflow graph or explicit orchestration with graph-like state and checkpoints"). Semantic Kernel is documented only as the predecessor/migration context; no Semantic Kernel code exists and none is claimed.

## Consequences
- Honest, verified Agent Framework usage in offline CI and full compose stack.
- Live FoundryChatClient path was verified Dec 27, 2026 with `gpt-4.1-mini` for supervisor routing, waiver planning, and recommendation; env torn down after evidence capture.
- No hands-on Semantic Kernel evidence; interview answers must explain the relationship accurately.

## Alternatives considered
- Semantic Kernel only: legacy direction, posting treats Agent Framework as current; would not demonstrate the unified successor.
- LangChain/custom loop: not the target stack; would not satisfy posting requirements.
- Foundry Agent Service for everything: central approval/write logic must remain in deterministic application code and SQL, not a hosted agent.
