"""Evidence run: pause at approval, restart the agent-api container, resume, execute once.

Requires the local Docker Compose stack to be running and the fine F-1105 still Open (clean stack).
Writes docs/evidence/m5-restart-resume.json.

Usage: LOCAL_BASE_URL=http://127.0.0.1:5173 uv run python scripts/integration/restart_resume_check.py
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

REPO_ROOT = Path(__file__).resolve().parents[2]
BASE_URL = os.environ.get("LOCAL_BASE_URL", "http://127.0.0.1:5173").rstrip("/")
OPS_URL = os.environ.get("LOCAL_OPS_URL", "http://127.0.0.1:8092").rstrip("/")
OUTPUT = REPO_ROOT / "docs" / "evidence" / "m5-restart-resume.json"


def _parse_sse(body: str) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    for block in body.split("\n\n"):
        data_lines = [line[5:].lstrip() for line in block.splitlines() if line.startswith("data:")]
        if data_lines:
            events.append(json.loads("\n".join(data_lines)))
    return events


def _wait_ready(client: httpx.Client, timeout: float = 90.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            response = client.get(f"{BASE_URL}/health/ready", timeout=3.0)
            if response.status_code == 200 and response.json().get("status") == "ready":
                return
        except httpx.HTTPError:
            pass
        time.sleep(1.0)
    raise TimeoutError("Agent API did not become ready after restart within 90 seconds.")


def main() -> int:
    message = "Can we waive fine F-1105? The item was returned before its due date."
    with httpx.Client(timeout=45.0) as client:
        _wait_ready(client)
        fine_before = client.get(f"{OPS_URL}/api/fines/F-1105").json()
        assert fine_before["status"] == "Open" and fine_before["outstandingAmount"] == 85.0, fine_before

        with client.stream(
            "POST",
            f"{BASE_URL}/api/runs",
            json={"message": message},
            headers={"X-Demo-Role": "staff", "X-Correlation-Id": "corr-restart-resume"},
        ) as response:
            assert response.status_code == 200
            body = "".join(response.iter_text())
        events = _parse_sse(body)
        draft = next(event["data"] for event in events if event["event"] == "draft.created")
        approval_required = next(event["data"] for event in events if event["event"] == "approval.required")
        waiver_id = draft["waiver_id"]
        approval_id = draft["approval_id"]
        assert approval_required["waiver_id"] == waiver_id
        paused_fine = client.get(f"{OPS_URL}/api/fines/F-1105").json()
        assert paused_fine == fine_before, "Balance must not change before approval"

        restart_started = time.monotonic()
        compose_env = os.environ.copy()
        docker = shutil.which("docker")
        if docker is None:
            raise RuntimeError("docker CLI was not found on PATH.")
        result = subprocess.run(  # noqa: S603 - fixed argv with the resolved docker binary
            [docker, "compose", "restart", "agent-api"],
            cwd=str(REPO_ROOT),
            env=compose_env,
            capture_output=True,
            text=True,
            check=True,
        )
        _wait_ready(client)
        restart_seconds = round(time.monotonic() - restart_started, 2)

        approval = client.post(
            f"{BASE_URL}/api/approvals/{waiver_id}/approve",
            json={"comment": "Resumed from persisted checkpoint after agent-api restart."},
            headers={"X-Demo-Role": "supervisor", "X-Correlation-Id": "corr-restart-approve"},
        )
        assert approval.status_code == 200, approval.text
        outcome = approval.json()
        assert outcome["status"] == "completed" and outcome["replayed"] is False
        execution = outcome["execution"]
        assert execution["fine_status"] == "Waived" and execution["amount_waived"] == 85.0
        assert execution["remaining_outstanding"] == 0.0

        duplicate = client.post(
            f"{BASE_URL}/api/approvals/{waiver_id}/approve",
            json={"comment": "Duplicate click after restart."},
            headers={"X-Demo-Role": "supervisor"},
        )
        assert duplicate.status_code == 200
        duplicate_outcome = duplicate.json()
        assert duplicate_outcome["replayed"] is True
        assert duplicate_outcome["execution"]["execution_id"] == execution["execution_id"]
        assert duplicate_outcome["events"] == []

        fine_after = client.get(f"{OPS_URL}/api/fines/F-1105").json()
        audit = client.get(f"{OPS_URL}/api/waivers/{waiver_id}/audit").json()
        assert fine_after["status"] == "Waived" and fine_after["outstandingAmount"] == 0.0
        event_types = [item["eventType"] for item in audit]
        assert event_types == [
            "waiver.created",
            "approval.requested",
            "approval.approved",
            "waiver.approved",
            "waiver.executed",
            "fine.waived",
            "execution.recorded",
        ]

    evidence = {
        "generatedAtUtc": datetime.now(UTC).isoformat(),
        "mode": "local-docker-compose-offline",
        "note": "Agent Framework scripted offline model; real .NET ops service, SQL Server, nginx, and BFF containers.",
        "fineId": "F-1105",
        "waiverId": waiver_id,
        "approvalId": approval_id,
        "pausedAtApproval": True,
        "fineBefore": fine_before,
        "fineAtPause": paused_fine,
        "restartCommand": "docker compose restart agent-api",
        "restartOutput": (result.stdout + result.stderr).strip(),
        "restartWaitSeconds": restart_seconds,
        "approvalOutcome": {
            "status": outcome["status"],
            "replayed": outcome["replayed"],
            "execution": execution,
            "events": [event["event"] for event in outcome["events"]],
        },
        "duplicateApproval": {
            "status": duplicate_outcome["status"],
            "replayed": duplicate_outcome["replayed"],
            "sameExecutionId": duplicate_outcome["execution"]["execution_id"] == execution["execution_id"],
            "events": duplicate_outcome["events"],
        },
        "fineAfter": fine_after,
        "auditEventTypes": event_types,
        "waiverExecutedAuditEvents": sum(1 for item in event_types if item == "waiver.executed"),
        "passed": True,
    }
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
    print(f"Restart-resume check passed. restartWaitSeconds={restart_seconds}. Wrote {OUTPUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
