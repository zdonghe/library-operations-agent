# ADR-0003: Two MCP servers split by domain with stage-specific allowlists

- Status: accepted
- Date: 2026-12-26

## Context
The posting names Model Context Protocol servers, tool calling, least privilege, and both C#/.NET and Python. One server with every tool would weaken boundaries and blur ownership.

## Decision
- Python policy MCP (`apps/policy-mcp`, official `mcp` 2.4.1, Streamable HTTP, stateless): read-only `search_policies` and `get_policy_section`.
- C#/.NET ops MCP (`apps/ops-service`, official `ModelContextProtocol.AspNetCore` 2.5.0): read-only `get_fine`, `get_loan`, `get_member_summary`, `get_library_hours`, `get_waiver_status`, `get_audit_trail`; draft `create_waiver_draft`; approval-required write `execute_waiver`.
- The BFF's `McpToolClient` enforces per-stage allowlists (`waiver_read`, `waiver_draft`, `waiver_execute`, `policy_read`); policy Q&A never receives ops tools; execution stage can call only `execute_waiver`.
- No shell, SQL, filesystem, or arbitrary URL tools are exposed.

## Consequences
- Protocol-level tests use official clients in both languages.
- Internal ingress required in Azure (external=false), local compose binds to 127.0.0.1.
- Python MCP v2 DNS-rebinding host check is disabled for internal hostnames; network isolation + read-only tool surface are the boundary and this is documented.
