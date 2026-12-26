# Library Operations Agent

A solo proof-of-concept with a fictional university library client and synthetic data. It explores a governed, approval-gated agent workflow on the Microsoft stack - Microsoft Agent Framework, Microsoft Foundry Agent Service, Azure AI Search, and MCP servers in Python and C#/.NET - and is evaluated against a golden task set with red-team tests.

> **Status: in progress (Milestone 0).** This README is a skeleton and is updated as each milestone produces evidence. Nothing here is production-ready. All data is synthetic. See [docs/preflight.md](docs/preflight.md) for the current environment report and blockers.

## What is being built

- **Fine waiver workflow:** a staff request to review a contested overdue fine is routed to a governed planner/worker workflow. Read-only MCP tools gather evidence through a C#/.NET domain service; Azure AI Search provides cited policy sections; the workflow pauses at an approval boundary. A supervisor approves or rejects; only an approved, unexpired, idempotency-keyed execution changes the fine balance and appends immutable audit events.
- **Policy Q&A:** a Microsoft Foundry Agent Service prompt agent with an Azure AI Search tool answers policy questions with section citations and no access to write tools.
- **Safety and evaluation:** Content Safety Prompt Shields, schema validation, indirect prompt-injection tests, approval and idempotency tests, retrieval and workflow evaluation, and a held-out golden dataset.

## Roadmap and status

| Milestone | Scope | Status |
|---|---|---|
| M0 | Pre-flight, Azure quota check, budget, public repo scaffold | Local pre-flight done; **Azure login/budget/quota blocked** |
| M1 | C#/.NET 10 domain service, Azure SQL, REST API, MCP server, tests | Planned |
| M2 | Synthetic policy corpus, Azure AI Search indexing, Python policy MCP, retrieval evaluation | Planned |
| M3 | Python FastAPI BFF, Microsoft Agent Framework orchestration, Foundry policy agent, approval workflow | Planned |
| M4 | React 19 + TypeScript console, E2E and accessibility tests, peer usability | Planned |
| M5 | Bicep/azd Azure deployment, CI/CD, security, observability | Planned |
| M6 | Golden evaluation dataset, live evaluation, red teaming | Planned |
| M7 | Client brief, ADRs, runbooks, demo, case study, qualification coverage, interview guide | Planned |
| M8 | Optional stretch (Entra ID user auth, load test) | Not started |

## Repository layout

See the project specification for the intended layout. Directories are created as their milestone begins.

## License

MIT. See [LICENSE](LICENSE).
