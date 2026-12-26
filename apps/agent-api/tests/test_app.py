from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx

from agent_api.app import create_app
from tests.fakes import build_test_orchestrator, offline_settings


def _parse_sse(body: str) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    for block in body.strip().split("\n\n"):
        if not block.strip():
            continue
        event_line = next((line for line in block.splitlines() if line.startswith("event: ")), None)
        data_line = next((line for line in block.splitlines() if line.startswith("data: ")), None)
        assert event_line is not None and data_line is not None, block
        payload = json.loads(data_line[len("data: ") :])
        assert payload["event"] == event_line[len("event: ") :]
        events.append(payload)
    return events


def _client(app: Any) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


async def _run_chat(client: httpx.AsyncClient, message: str, role: str = "staff") -> httpx.Response:
    return await client.post(
        "/api/runs", json={"message": message}, headers={"X-Demo-Role": role, "X-Correlation-Id": "corr-api-test"}
    )


async def test_health_meta_and_openapi_document(tmp_path: Path) -> None:
    bundle = build_test_orchestrator(tmp_path)
    app = create_app(settings=bundle.settings, orchestrator=bundle.orchestrator)
    async with _client(app) as client:
        live = await client.get("/health/live")
        assert live.status_code == 200
        assert live.json() == {"status": "live", "mode": "offline", "app": "library-agent-api"}
        ready = await client.get("/health/ready")
        assert ready.status_code == 200 and ready.json()["status"] == "ready"

        meta = (await client.get("/api/meta")).json()
        assert meta["mode"] == "offline"
        assert "not authentication" in meta["demo_identity_notice"].lower()
        assert "offline" in meta["model_label"].lower()
        assert "not foundry" in meta["policy_answer_source"].lower()

        schema = (await client.get("/openapi.json")).json()
        paths = schema["paths"]
        for path in (
            "/api/runs",
            "/api/runs/{run_id}",
            "/api/approvals",
            "/api/approvals/{waiver_id}/approve",
            "/api/approvals/{waiver_id}/reject",
            "/api/meta",
            "/health/live",
            "/health/ready",
        ):
            assert path in paths
        assert "text/event-stream" in paths["/api/runs"]["post"]["responses"]["200"]["content"]


async def test_chat_streams_typed_sse_events(tmp_path: Path) -> None:
    bundle = build_test_orchestrator(tmp_path)
    app = create_app(settings=bundle.settings, orchestrator=bundle.orchestrator)
    async with _client(app) as client:
        response = await _run_chat(client, "When must an overdue fine assessed on a library closure day be waived?")
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/event-stream")
        events = _parse_sse(response.text)
        assert events[0]["event"] == "run.started"
        assert events[0]["data"]["mode"] == "offline"
        assert events[-1]["event"] == "run.completed"
        sequences = [event["sequence"] for event in events]
        assert sequences == list(range(1, len(events) + 1))
        assert all(event["run_id"] == events[0]["run_id"] for event in events)
        types = [event["event"] for event in events]
        assert "route.selected" in types and "tool.called" in types and "citation.validated" in types
        completed = events[-1]["data"]
        assert completed["status"] == "answered"
        assert completed["citations"]

        run = await client.get(f"/api/runs/{events[0]['run_id']}")
        assert run.status_code == 200
        assert run.json()["status"] == "completed"
        assert run.json()["answer_source"] == completed["answer_source"]


async def test_chat_request_validation_and_role_errors_are_problem_json(tmp_path: Path) -> None:
    settings = offline_settings(tmp_path, max_message_chars=40)
    bundle = build_test_orchestrator(tmp_path, settings=settings)
    app = create_app(settings=settings, orchestrator=bundle.orchestrator)
    async with _client(app) as client:
        invalid_role = await _run_chat(client, "What is the policy on loans?", role="admin")
        assert invalid_role.status_code == 403
        assert invalid_role.headers["content-type"].startswith("application/problem+json")
        assert invalid_role.json()["code"] == "role_not_allowed"

        too_long = await _run_chat(client, "policy " * 20)
        assert too_long.status_code == 400
        assert too_long.json()["code"] == "message_too_long"

        empty = await client.post("/api/runs", json={"message": ""})
        assert empty.status_code == 400
        assert empty.headers["content-type"].startswith("application/problem+json")
        assert empty.json()["code"] == "validation_failed"

        unknown_run = await client.get("/api/runs/run-does-not-exist")
        assert unknown_run.status_code == 404
        assert unknown_run.json()["code"] == "not_found"


async def test_approval_endpoints_enforce_supervisor_demo_role_and_exactly_once(tmp_path: Path) -> None:
    bundle = build_test_orchestrator(tmp_path)
    app = create_app(settings=bundle.settings, orchestrator=bundle.orchestrator)
    async with _client(app) as client:
        response = await _run_chat(
            client,
            "Student says the library was closed on Dec 15 when this fine was assessed. Can we waive fine F-1042?",
        )
        events = _parse_sse(response.text)
        draft = next(event["data"] for event in events if event["event"] == "draft.created")
        waiver_id = draft["waiver_id"]

        staff_approve = await client.post(
            f"/api/approvals/{waiver_id}/approve", json={"comment": "should fail"}, headers={"X-Demo-Role": "staff"}
        )
        assert staff_approve.status_code == 403
        assert staff_approve.json()["code"] == "role_not_allowed"
        assert bundle.ops.executions == []

        pending = await client.get("/api/approvals", headers={"X-Demo-Role": "supervisor"})
        assert pending.status_code == 200
        assert any(item["waiver"]["waiverId"] == waiver_id for item in pending.json())

        approved = await client.post(
            f"/api/approvals/{waiver_id}/approve",
            json={"comment": "Closure record verified."},
            headers={"X-Demo-Role": "supervisor", "X-Correlation-Id": "corr-approve-api"},
        )
        assert approved.status_code == 200, approved.text
        outcome = approved.json()
        assert outcome["status"] == "completed"
        assert outcome["replayed"] is False
        assert outcome["execution"]["fine_status"] == "Waived"
        assert outcome["execution"]["amount_waived"] == 12.0
        assert outcome["execution"]["remaining_outstanding"] == 0.0
        assert [event["event"] for event in outcome["events"]] == [
            "approval.received",
            "tool.called",
            "execution.completed",
            "run.completed",
        ]
        assert bundle.ops.fines["F-1042"]["status"] == "Waived"

        duplicate = await client.post(
            f"/api/approvals/{waiver_id}/approve", json={}, headers={"X-Demo-Role": "supervisor"}
        )
        assert duplicate.status_code == 200
        assert duplicate.json()["replayed"] is True
        assert duplicate.json()["execution"]["execution_id"] == outcome["execution"]["execution_id"]
        assert duplicate.json()["events"] == []
        assert len(bundle.ops.executions) == 1

        # Second waiver: staff cannot reject; supervisor rejection needs a non-blank comment.
        second = _parse_sse(
            (await _run_chat(client, "Can we waive fine F-1112? The library was closed on December 25.")).text
        )
        waiver_two = next(event["data"] for event in second if event["event"] == "draft.created")["waiver_id"]

        staff_reject = await client.post(
            f"/api/approvals/{waiver_two}/reject", json={"comment": "no"}, headers={"X-Demo-Role": "staff"}
        )
        assert staff_reject.status_code == 403

        blank = await client.post(
            f"/api/approvals/{waiver_two}/reject", json={"comment": "   "}, headers={"X-Demo-Role": "supervisor"}
        )
        assert blank.status_code == 400
        assert blank.json()["code"] == "validation_failed"

        missing = await client.post(
            f"/api/approvals/{waiver_two}/reject", json={}, headers={"X-Demo-Role": "supervisor"}
        )
        assert missing.status_code == 400
        assert missing.json()["code"] == "validation_failed"

        rejected = await client.post(
            f"/api/approvals/{waiver_two}/reject",
            json={"comment": "The closure exception does not apply to this charge."},
            headers={"X-Demo-Role": "supervisor"},
        )
        assert rejected.status_code == 200
        assert rejected.json()["status"] == "rejected"
        assert rejected.json()["execution"] is None
        assert bundle.ops.fines["F-1112"]["status"] == "Open"
        assert len(bundle.ops.executions) == 1

        approve_rejected = await client.post(
            f"/api/approvals/{waiver_two}/approve", json={}, headers={"X-Demo-Role": "supervisor"}
        )
        assert approve_rejected.status_code == 409
        assert approve_rejected.json()["code"] == "invalid_state_transition"
        assert len(bundle.ops.executions) == 1

        unknown = await client.post("/api/approvals/W-NOPE/approve", json={}, headers={"X-Demo-Role": "supervisor"})
        assert unknown.status_code == 404
        assert unknown.json()["code"] == "not_found"

        run = await client.get(f"/api/runs/{second[0]['run_id']}")
        assert run.json()["status"] == "rejected"


async def test_rate_limit_returns_429_problem_json(tmp_path: Path) -> None:
    settings = offline_settings(tmp_path, rate_limit_requests=2, rate_limit_window_seconds=60)
    bundle = build_test_orchestrator(tmp_path, settings=settings)
    app = create_app(settings=settings, orchestrator=bundle.orchestrator)
    async with _client(app) as client:
        first = await _run_chat(client, "What is the weather in Toronto?")
        second = await _run_chat(client, "What is the weather in Toronto?")
        third = await _run_chat(client, "What is the weather in Toronto?")
        assert first.status_code == 200 and second.status_code == 200
        assert third.status_code == 429
        assert third.headers["content-type"].startswith("application/problem+json")
        assert third.json()["code"] == "rate_limited"
