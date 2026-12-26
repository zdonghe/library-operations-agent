"""Typed SSE events emitted by workflows. Payloads contain concise summaries, never chain-of-thought."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class EventType:
    RUN_STARTED = "run.started"
    SAFETY_SCREENED = "safety.screened"
    SAFETY_BLOCKED = "safety.blocked"
    SAFETY_DEGRADED = "safety.degraded"
    ROUTE_SELECTED = "route.selected"
    PLAN_CREATED = "plan.created"
    TOOL_CALLED = "tool.called"
    TOOL_FAILED = "tool.failed"
    CITATION_VALIDATED = "citation.validated"
    CITATION_INVALID = "citation.invalid"
    RECOMMENDATION_READY = "recommendation.ready"
    DRAFT_CREATED = "draft.created"
    APPROVAL_REQUIRED = "approval.required"
    APPROVAL_RECEIVED = "approval.received"
    EXECUTION_COMPLETED = "execution.completed"
    RUN_COMPLETED = "run.completed"
    RUN_FAILED = "run.failed"


class SseEvent(BaseModel):
    """One server-sent event: event name, run id, monotonic sequence, timestamp, JSON-safe data."""

    model_config = ConfigDict(populate_by_name=True)

    event: str
    run_id: str
    sequence: int = Field(ge=1)
    occurred_at: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())
    data: dict[str, Any] = Field(default_factory=dict)

    def to_sse(self) -> str:
        payload = self.model_dump_json(by_alias=True)
        return f"event: {self.event}\ndata: {payload}\n\n"


def serialize_event_data(data: dict[str, Any]) -> dict[str, Any]:
    """Ensure event data is JSON-safe (no Decimal/datetime/secret objects)."""

    return json.loads(json.dumps(data, default=str))
