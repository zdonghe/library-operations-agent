# ADR-0009: Demo role selector is simulated identity, not authentication

- Status: accepted for PoC; real Entra ID auth deferred to optional stretch (M8)
- Date: 2026-12-26

## Context
A real Entra ID app registration, MSAL React login, JWT validation, and app-role enforcement were deferred/not implemented (optional M8 stretch) and expand scope beyond the approval-gated agent core. The console still needs Staff vs Supervisor behavior for the demo and tests.

## Decision
Use an explicit `X-Demo-Role` request header (`staff` default, `supervisor` for decisions). The BFF rejects unknown roles and non-supervisor approvals/rejections; the .NET service separately enforces separation of duties (creator cannot approve) and approval state regardless of caller. The UI shows a persistent amber banner: role selection is simulated, not authentication, and no real data is used. The ops internal execute route requires a marker header (`X-Internal-Caller`) and is intended to be reachable only through internal ingress in Azure.

## Consequences
- Clear, honest demo; role tests pass offline and in the full stack.
- Headers are spoofable; never use this as real auth. Production needs Entra ID user auth, supervisor app role, token validation in BFF and ops service, and real actor ids in audit (M8 protocol in limitations/runbook notes).
- App container ports bind 127.0.0.1 locally to reduce exposure.
