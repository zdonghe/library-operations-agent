"""REST client for the .NET operations service (approvals, waivers, audit queries)."""

from __future__ import annotations

from typing import Any, Protocol

import httpx


class OpsApiError(Exception):
    """An error response from the .NET ops service, preserving Problem Details fields."""

    def __init__(self, *, status_code: int, code: str, title: str, detail: str) -> None:
        super().__init__(f"{status_code} {code}: {detail}")
        self.status_code = status_code
        self.code = code
        self.title = title
        self.detail = detail


class OpsGateway(Protocol):
    """Approval/decision gateway abstraction (faked in unit tests)."""

    async def list_pending_approvals(self) -> list[dict[str, Any]]: ...

    async def get_approval(self, approval_id: str) -> dict[str, Any]: ...

    async def get_waiver(self, waiver_id: str) -> dict[str, Any]: ...

    async def get_audit_trail(self, waiver_id: str) -> list[dict[str, Any]]: ...

    async def approve_waiver(
        self, waiver_id: str, *, actor: str, comment: str | None, correlation_id: str
    ) -> dict[str, Any]: ...

    async def reject_waiver(
        self, waiver_id: str, *, actor: str, comment: str, correlation_id: str
    ) -> dict[str, Any]: ...


class OpsApiClient:
    """HTTP client for the ops service REST endpoints."""

    def __init__(self, base_url: str, *, timeout_seconds: float = 10.0) -> None:
        self._client = httpx.AsyncClient(base_url=base_url.rstrip("/"), timeout=timeout_seconds)

    async def close(self) -> None:
        await self._client.aclose()

    async def _request(
        self,
        method: str,
        path: str,
        *,
        actor: str | None = None,
        correlation_id: str | None = None,
        json_body: dict[str, Any] | None = None,
    ) -> Any:
        headers: dict[str, str] = {}
        if actor:
            headers["X-Actor"] = actor
        if correlation_id:
            headers["X-Correlation-Id"] = correlation_id
        try:
            response = await self._client.request(method, path, headers=headers, json=json_body)
        except httpx.HTTPError as exc:
            raise OpsApiError(
                status_code=503,
                code="ops_service_unavailable",
                title="Operations service unavailable",
                detail=f"Could not reach the operations service ({type(exc).__name__}).",
            ) from exc
        if response.status_code >= 400:
            try:
                problem = response.json()
            except ValueError:
                problem = {}
            raise OpsApiError(
                status_code=response.status_code,
                code=str(problem.get("code", "ops_service_error")),
                title=str(problem.get("title", "Operations service error")),
                detail=str(problem.get("detail", "The operations service rejected the request.")),
            )
        return response.json()

    async def list_pending_approvals(self) -> list[dict[str, Any]]:
        data: Any = await self._request("GET", "/api/approvals?status=Pending")
        return list(data) if isinstance(data, list) else []

    async def get_approval(self, approval_id: str) -> dict[str, Any]:
        data: Any = await self._request("GET", f"/api/approvals/{approval_id}")
        return dict(data)

    async def get_waiver(self, waiver_id: str) -> dict[str, Any]:
        data: Any = await self._request("GET", f"/api/waivers/{waiver_id}")
        return dict(data)

    async def get_audit_trail(self, waiver_id: str) -> list[dict[str, Any]]:
        data: Any = await self._request("GET", f"/api/waivers/{waiver_id}/audit")
        return list(data) if isinstance(data, list) else []

    async def approve_waiver(
        self, waiver_id: str, *, actor: str, comment: str | None, correlation_id: str
    ) -> dict[str, Any]:
        data: Any = await self._request(
            "POST",
            f"/api/waivers/{waiver_id}/approve",
            actor=actor,
            correlation_id=correlation_id,
            json_body={"comment": comment},
        )
        return dict(data)

    async def reject_waiver(self, waiver_id: str, *, actor: str, comment: str, correlation_id: str) -> dict[str, Any]:
        data: Any = await self._request(
            "POST",
            f"/api/waivers/{waiver_id}/reject",
            actor=actor,
            correlation_id=correlation_id,
            json_body={"comment": comment},
        )
        return dict(data)
