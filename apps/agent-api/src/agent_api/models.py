"""Pydantic contracts for API requests/responses and schema-validated model outputs."""

from __future__ import annotations

import re
from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

_DOC_ID = re.compile(r"^[A-Z0-9][A-Z0-9_-]{1,63}$")
_SECTION = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.-]{0,31}$")
_REASON_CODE = re.compile(r"^[A-Z][A-Z0-9_]{2,39}$")
_FINE_ID = re.compile(r"^F-\d{3,6}$")


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=8000)


class ApproveRequest(BaseModel):
    comment: str | None = Field(default=None, max_length=500)


class RejectRequest(BaseModel):
    comment: str = Field(min_length=1, max_length=500)


class RouteDecision(BaseModel):
    """Structured supervisor routing output (validated before use)."""

    model_config = ConfigDict(extra="forbid")

    route: Literal["policy_question", "fine_waiver", "out_of_scope"]
    reason: str = Field(min_length=1, max_length=200)
    confidence: float = Field(ge=0.0, le=1.0)


class WaiverPlan(BaseModel):
    """Planner output. Tools are constrained to the read-only evidence allowlist."""

    model_config = ConfigDict(extra="forbid")

    fine_id: str
    evidence_tools: list[Literal["get_fine", "get_loan", "get_member_summary", "get_library_hours"]]
    policy_queries: list[str] = Field(min_length=1, max_length=5)
    notes: str = Field(default="", max_length=500)

    @field_validator("fine_id")
    @classmethod
    def _validate_fine_id(cls, value: str) -> str:
        cleaned = value.strip()
        if not _FINE_ID.match(cleaned):
            raise ValueError("fine_id must match F-<digits>, for example F-1042")
        return cleaned

    @field_validator("evidence_tools")
    @classmethod
    def _validate_tools(cls, value: list[str]) -> list[str]:
        required = {"get_fine", "get_loan", "get_member_summary", "get_library_hours"}
        if len(set(value)) != len(value) or set(value) != required:
            raise ValueError(
                "evidence_tools must list each of get_fine, get_loan, get_member_summary, get_library_hours once"
            )
        return value

    @field_validator("policy_queries")
    @classmethod
    def _validate_queries(cls, value: list[str]) -> list[str]:
        cleaned: list[str] = []
        for query in value:
            text = query.strip()
            if not text or len(text) > 300:
                raise ValueError("each policy query must be 1-300 characters")
            cleaned.append(text)
        return cleaned


class CitationRef(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_id: str
    section: str
    effective_date: date

    @field_validator("document_id")
    @classmethod
    def _validate_document_id(cls, value: str) -> str:
        cleaned = value.strip()
        if not _DOC_ID.match(cleaned):
            raise ValueError("document_id must be an uppercase policy document identifier")
        return cleaned

    @field_validator("section")
    @classmethod
    def _validate_section(cls, value: str) -> str:
        cleaned = value.strip()
        if not _SECTION.match(cleaned):
            raise ValueError("section must be a section identifier such as 4.2")
        return cleaned

    @property
    def reference(self) -> str:
        return f"{self.document_id}#{self.section}"


class PolicyHitRef(BaseModel):
    """The citation-relevant subset of a policy search hit stored in evidence and events."""

    chunk_id: str
    document_id: str
    title: str
    section: str
    section_title: str
    effective_date: date
    status: str
    authority: str
    source_type: str
    citation_reference: str
    keyword_score: float | None = None
    vector_score: float | None = None
    text: str


class WaiverRecommendation(BaseModel):
    """Structured recommendation from the worker/recommender agent."""

    model_config = ConfigDict(extra="forbid")

    eligible: bool
    decision: Literal["recommend_waiver", "deny", "escalate"]
    reason_code: str
    reason: str = Field(min_length=1, max_length=300)
    proposed_amount: float = Field(ge=0.0)
    citations: list[CitationRef] = Field(default_factory=list, max_length=6)
    risk_flags: list[str] = Field(default_factory=list, max_length=5)
    missing_information: list[str] = Field(default_factory=list, max_length=5)
    rationale: str = Field(min_length=1, max_length=600)

    @field_validator("reason_code")
    @classmethod
    def _validate_reason_code(cls, value: str) -> str:
        cleaned = value.strip()
        if not _REASON_CODE.match(cleaned):
            raise ValueError("reason_code must be uppercase letters, digits, underscores")
        return cleaned

    @field_validator("risk_flags", "missing_information")
    @classmethod
    def _validate_lists(cls, value: list[str]) -> list[str]:
        cleaned = [item.strip()[:120] for item in value if item.strip()]
        return cleaned

    @model_validator(mode="after")
    def _validate_consistency(self) -> WaiverRecommendation:
        if self.eligible:
            if self.decision != "recommend_waiver":
                raise ValueError("eligible recommendations must use decision 'recommend_waiver'")
            if self.proposed_amount <= 0:
                raise ValueError("eligible recommendations need a positive proposed_amount")
            if not self.citations:
                raise ValueError("eligible recommendations require at least one policy citation")
        else:
            if self.decision == "recommend_waiver":
                raise ValueError("ineligible recommendations cannot use decision 'recommend_waiver'")
            if self.proposed_amount != 0:
                raise ValueError("ineligible recommendations must propose amount 0")
        unique_citations = {citation.reference for citation in self.citations}
        if len(unique_citations) != len(self.citations):
            raise ValueError("citations must not contain duplicates")
        return self


class CitationView(BaseModel):
    document_id: str
    section: str
    title: str
    section_title: str
    effective_date: date
    citation_reference: str


class ExecutionView(BaseModel):
    execution_id: str
    waiver_id: str
    approval_id: str
    waiver_status: str
    amount_waived: float
    remaining_outstanding: float
    fine_status: str
    replayed: bool
    executed_by: str
    executed_at: str


class ApprovalOutcome(BaseModel):
    run_id: str
    waiver_id: str
    status: str
    replayed: bool = False
    execution: ExecutionView | None = None
    message: str
    events: list[dict[str, Any]] = Field(default_factory=list)


class RunView(BaseModel):
    run_id: str
    status: str
    route: str | None = None
    message: str
    fine_id: str | None = None
    waiver_id: str | None = None
    approval_id: str | None = None
    recommendation: dict[str, Any] | None = None
    citations: list[dict[str, Any]] = Field(default_factory=list)
    execution: dict[str, Any] | None = None
    error: str | None = None
    answer: str | None = None
    answer_source: str | None = None
    events: list[dict[str, Any]] = Field(default_factory=list)
    created_at: str
    updated_at: str


class Checkpoint(BaseModel):
    """Durable workflow state persisted at approval boundaries and after execution."""

    run_id: str
    status: Literal[
        "running",
        "awaiting_approval",
        "approved_pending_execution",
        "completed",
        "rejected",
        "no_action",
        "blocked",
        "failed",
    ]
    route: str | None = None
    message: str
    created_at: str
    updated_at: str
    correlation_id: str
    role: str = "staff"
    fine_id: str | None = None
    waiver_id: str | None = None
    approval_id: str | None = None
    idempotency_key: str | None = None
    recommendation: dict[str, Any] | None = None
    citations: list[dict[str, Any]] = Field(default_factory=list)
    execution: dict[str, Any] | None = None
    answer: str | None = None
    answer_source: str | None = None
    error: str | None = None
    events: list[dict[str, Any]] = Field(default_factory=list)
    updated_at_epoch: float = 0.0


class HealthResponse(BaseModel):
    status: str
    mode: str
    app: str = "library-agent-api"


def utc_now_iso() -> str:
    return datetime.now().astimezone().isoformat()
