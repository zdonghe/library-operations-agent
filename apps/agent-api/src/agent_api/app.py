"""FastAPI BFF: typed SSE chat runs, approval endpoints, health, rate limits, and Problem errors."""

from __future__ import annotations

import asyncio
import logging
import time
from collections import deque
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from typing import Any

import httpx
from fastapi import FastAPI, Header, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse

from agent_api.config import Settings
from agent_api.errors import (
    InvalidDecisionError,
    RoleNotAllowedError,
    WaiverDecisionConflictError,
    WorkflowNotFoundError,
)
from agent_api.models import (
    ApprovalOutcome,
    ApproveRequest,
    ChatRequest,
    HealthResponse,
    RejectRequest,
    RunView,
)
from agent_api.orchestrator import DEMO_ROLE_ACTORS, Orchestrator
from agent_api.runtime import build_orchestrator

LOGGER = logging.getLogger("agent_api.app")


def _problem(status_code: int, code: str, title: str, detail: str) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        media_type="application/problem+json",
        content={
            "type": f"https://library-operations-agent.invalid/problems/{code}",
            "title": title,
            "status": status_code,
            "detail": detail,
            "code": code,
        },
    )


class SlidingWindowLimiter:
    """Small in-process rate limiter for the single-replica demo BFF (not a distributed guarantee)."""

    def __init__(self, limit: int, window_seconds: int) -> None:
        self._limit = max(1, limit)
        self._window = float(window_seconds)
        self._hits: dict[str, deque[float]] = {}

    def allow(self, key: str, now: float) -> bool:
        window = self._hits.setdefault(key, deque())
        cutoff = now - self._window
        while window and window[0] <= cutoff:
            window.popleft()
        if len(window) >= self._limit:
            return False
        window.append(now)
        if len(self._hits) > 1000:
            for stale_key in [k for k, v in self._hits.items() if not v or v[-1] <= cutoff][:50]:
                self._hits.pop(stale_key, None)
        return True


def _get_orchestrator(request: Request) -> Orchestrator:
    orchestrator: Orchestrator | None = getattr(request.app.state, "orchestrator", None)
    if orchestrator is None:  # pragma: no cover - lifespan always sets it
        raise RuntimeError("Orchestrator is not initialized.")
    return orchestrator


def _role_or_default(role_header: str | None) -> str:
    role = (role_header or "staff").strip().lower()
    if role not in DEMO_ROLE_ACTORS:
        raise RoleNotAllowedError("Unknown demo role. Use 'staff' or 'supervisor'.")
    return role


def create_app(
    settings: Settings | None = None,
    *,
    orchestrator_factory: Callable[[], Orchestrator] | None = None,
    orchestrator: Orchestrator | None = None,
) -> FastAPI:
    resolved = settings or Settings.from_env()

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        instance = orchestrator
        if instance is None:
            factory = orchestrator_factory or (lambda: build_orchestrator(resolved))
            instance = factory()
        application.state.orchestrator = instance
        application.state.settings = resolved
        try:
            yield
        finally:
            await instance.close()

    app = FastAPI(
        title="Library Operations Agent BFF",
        version="1.0.0",
        description=(
            "Backend-for-frontend and Microsoft Agent Framework orchestrator for a synthetic university library. "
            "Solo proof-of-concept: demo role headers are simulated identity, not authentication."
        ),
        lifespan=lifespan,
    )
    app.state.settings = resolved
    if orchestrator is not None:
        app.state.orchestrator = orchestrator

    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(resolved.web_origins),
        allow_credentials=False,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Content-Type", "X-Demo-Role", "X-Correlation-Id"],
    )

    limiter = SlidingWindowLimiter(resolved.rate_limit_requests, resolved.rate_limit_window_seconds)

    @app.middleware("http")
    async def rate_limit_middleware(request: Request, call_next: Any) -> Any:
        if request.method == "POST" and request.url.path.startswith("/api/"):
            client_host = request.client.host if request.client else "unknown"
            if not limiter.allow(client_host, time.monotonic()):
                return _problem(429, "rate_limited", "Too many requests", "Rate limit exceeded. Please retry shortly.")
        return await call_next(request)

    @app.exception_handler(RoleNotAllowedError)
    async def handle_role(_request: Request, exc: RoleNotAllowedError) -> JSONResponse:
        return _problem(403, "role_not_allowed", "Role not allowed", str(exc))

    @app.exception_handler(WorkflowNotFoundError)
    async def handle_not_found(_request: Request, exc: WorkflowNotFoundError) -> JSONResponse:
        return _problem(404, "not_found", "Not found", str(exc))

    @app.exception_handler(WaiverDecisionConflictError)
    async def handle_conflict(_request: Request, exc: WaiverDecisionConflictError) -> JSONResponse:
        return _problem(exc.status_code, exc.code, "Decision conflict", str(exc))

    @app.exception_handler(InvalidDecisionError)
    async def handle_invalid(_request: Request, exc: InvalidDecisionError) -> JSONResponse:
        return _problem(400, exc.code, "Invalid request", str(exc))

    @app.exception_handler(RequestValidationError)
    async def handle_validation(_request: Request, exc: RequestValidationError) -> JSONResponse:
        errors = exc.errors()
        first = errors[0] if errors else {}
        location = ".".join(str(part) for part in first.get("loc", []) if part != "body") or "request"
        detail = f"{location}: {first.get('msg', 'invalid value')}"
        return _problem(400, "validation_failed", "Invalid request", detail)

    @app.exception_handler(Exception)
    async def handle_unexpected(_request: Request, exc: Exception) -> JSONResponse:
        LOGGER.exception("Unhandled BFF error: %s", type(exc).__name__)
        return _problem(
            500, "internal_error", "Internal server error", "An internal error occurred. No action was taken."
        )

    @app.get("/health/live", response_model=HealthResponse)
    async def health_live() -> HealthResponse:
        return HealthResponse(status="live", mode=resolved.mode)

    @app.get("/health/ready", response_model=HealthResponse)
    async def health_ready(request: Request) -> Any:
        if resolved.mode != "live":
            return HealthResponse(status="ready", mode="offline")
        policy_health = resolved.policy_mcp_url.removesuffix("/mcp").rstrip("/") + "/health"
        try:
            async with httpx.AsyncClient(timeout=3.0) as client:
                ops_response, policy_response = await asyncio.gather(
                    client.get(f"{resolved.ops_api_url}/health/ready"),
                    client.get(policy_health),
                )
            if ops_response.status_code != 200 or policy_response.status_code != 200:
                return _problem(503, "dependency_unavailable", "Not ready", "A downstream service is not ready.")
        except httpx.HTTPError:
            return _problem(503, "dependency_unavailable", "Not ready", "A downstream service could not be reached.")
        del request
        return HealthResponse(status="ready", mode="live")

    @app.get("/api/meta")
    async def meta(request: Request) -> dict[str, Any]:
        orchestrator_instance = _get_orchestrator(request)
        return {
            "mode": orchestrator_instance.settings.mode,
            "model_label": orchestrator_instance.model_label,
            "safety_provider": orchestrator_instance.safety_provider,
            "policy_answer_source": orchestrator_instance.policy_answer_source,
            "as_of_date": orchestrator_instance.settings.as_of_date.isoformat(),
            "demo_identity_notice": "Role selection is simulated demo identity, not authentication.",
        }

    @app.post(
        "/api/runs",
        summary="Stream one governed assistant run as typed SSE events",
        responses={
            200: {
                "content": {"text/event-stream": {}},
                "description": "Typed SSE stream: route.selected, tool.called, recommendation.ready, approval.required or run.completed.",
            }
        },
    )
    async def create_run(
        payload: ChatRequest,
        request: Request,
        x_demo_role: str | None = Header(default=None, alias="X-Demo-Role"),
        x_correlation_id: str | None = Header(default=None, alias="X-Correlation-Id"),
    ) -> StreamingResponse:
        orchestrator_instance = _get_orchestrator(request)
        role = _role_or_default(x_demo_role)
        if len(payload.message.strip()) > orchestrator_instance.settings.max_message_chars:
            raise InvalidDecisionError(
                f"Message must be at most {orchestrator_instance.settings.max_message_chars} characters.",
                code="message_too_long",
            )

        async def event_stream() -> AsyncIterator[str]:
            async for event in orchestrator_instance.stream_chat(
                payload.message, role=role, correlation_id=x_correlation_id
            ):
                yield event.to_sse()

        return StreamingResponse(
            event_stream(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            },
        )

    @app.get("/api/runs/{run_id}", response_model=RunView)
    async def get_run(run_id: str, request: Request) -> RunView:
        run = await _get_orchestrator(request).get_run(run_id)
        if run is None:
            raise WorkflowNotFoundError(f"Run {run_id} was not found.")
        return run

    @app.get("/api/waivers/{waiver_id}/run", response_model=RunView)
    async def get_waiver_run(waiver_id: str, request: Request) -> RunView:
        run = await _get_orchestrator(request).get_waiver_run(waiver_id)
        if run is None:
            raise WorkflowNotFoundError(f"Waiver {waiver_id} was not found in workflow checkpoints.")
        return run

    @app.get("/api/approvals")
    async def list_approvals(
        request: Request,
        x_demo_role: str | None = Header(default=None, alias="X-Demo-Role"),
    ) -> list[dict[str, Any]]:
        _role_or_default(x_demo_role)
        return await _get_orchestrator(request).list_pending_approvals()

    @app.post("/api/approvals/{waiver_id}/approve", response_model=ApprovalOutcome)
    async def approve_waiver(
        waiver_id: str,
        payload: ApproveRequest,
        request: Request,
        x_demo_role: str | None = Header(default=None, alias="X-Demo-Role"),
        x_correlation_id: str | None = Header(default=None, alias="X-Correlation-Id"),
    ) -> ApprovalOutcome:
        orchestrator_instance = _get_orchestrator(request)
        role = _role_or_default(x_demo_role)
        if role != "supervisor":
            raise RoleNotAllowedError("Supervisor demo role is required for approval decisions.")
        return await orchestrator_instance.approve(
            waiver_id, role=role, comment=payload.comment, correlation_id=x_correlation_id
        )

    @app.post("/api/approvals/{waiver_id}/reject", response_model=ApprovalOutcome)
    async def reject_waiver(
        waiver_id: str,
        payload: RejectRequest,
        request: Request,
        x_demo_role: str | None = Header(default=None, alias="X-Demo-Role"),
        x_correlation_id: str | None = Header(default=None, alias="X-Correlation-Id"),
    ) -> ApprovalOutcome:
        orchestrator_instance = _get_orchestrator(request)
        role = _role_or_default(x_demo_role)
        if role != "supervisor":
            raise RoleNotAllowedError("Supervisor demo role is required for approval decisions.")
        return await orchestrator_instance.reject(
            waiver_id, role=role, comment=payload.comment, correlation_id=x_correlation_id
        )

    return app
