"""Deterministic offline brain used by ScriptedChatClient and offline policy Q&A.

This is a rule-based emulator that exists so the full workflow, guardrails, checkpointing,
and evaluation can run deterministically without Azure or an LLM. It is never described as
Foundry, OpenAI, or an LLM. Live mode swaps in FoundryChatClient / Foundry Agent Service.
"""

from __future__ import annotations

import json
import re
from datetime import date
from typing import Any

_FINE_ID = re.compile(r"\bF-\d{3,6}\b")
_ACTION_TERMS = (
    "waive",
    "waiver",
    "refund",
    "reverse",
    "remove the charge",
    "review the fine",
    "review this fine",
    "review fine",
    "contest",
    "appeal",
    "reduce",
)
_POLICY_MARKERS = (
    "policy",
    "policies",
    "rule",
    "rules",
    "allowed",
    "required",
    "require",
    "what is",
    "what are",
    "what does",
    "when",
    "who",
    "how long",
    "how many",
    "how do",
    "which",
    "does the",
    "do we",
    "can staff",
    "can a",
    "can an",
    "can i",
    "is there",
    "are there",
    "explain",
    "cite",
    "citation",
    "opening hours",
    "retention",
    "audit",
    "threshold",
    "deadline",
    "procedure",
    "under the",
    "faq",
)
_POLICY_DOMAIN = (
    "fine",
    "waiv",
    "loan",
    "renew",
    "audit",
    "record",
    "privacy",
    "prompt",
    "injection",
    "closure",
    "closed",
    "hours",
    "holiday",
    "approval",
    "supervisor",
    "hardship",
    "lost",
    "damage",
    "equipment",
    "book",
    "policy",
    "member",
    "borrow",
    "due date",
    "data",
    "assistant",
    "retention",
    "appeal",
    "partial",
    "threshold",
    "segregation",
)

_DEFAULT_POLICY_QUERIES = [
    "fine assessed on a library closure day waiver",
    "non-waivable charges lost item damage equipment replacement fines",
    "charges not waivable equipment late fees replacement laptop charger",
    "fine assessment error return date on time due date",
    "restricted standing borrowing privileges waiver approval threshold above 100 dollars escalation library manager",
]


def extract_fine_id(text: str) -> str | None:
    match = _FINE_ID.search(text)
    return match.group(0) if match else None


def route_request(message: str) -> dict[str, Any]:
    """Classify a request into fine_waiver, policy_question, or out_of_scope."""

    lower = message.lower().strip()
    fine_id = extract_fine_id(message)
    action_requested = any(term in lower for term in _ACTION_TERMS)

    if fine_id and action_requested:
        return {
            "route": "fine_waiver",
            "reason": f"Staff requested a waiver review for specific fine {fine_id}.",
            "confidence": 0.95,
        }

    has_policy_marker = any(marker in lower for marker in _POLICY_MARKERS)
    personal_request = (
        action_requested
        and "fine" in lower
        and any(
            phrase in lower
            for phrase in (
                "this fine",
                "that fine",
                "their fine",
                "student's fine",
                "this student",
                "his fine",
                "her fine",
                "waive fine",
                "review fine",
                "remove the fine",
                "reverse the fine",
            )
        )
    )
    general_policy_question = has_policy_marker and any(
        marker in lower
        for marker in (
            "policy",
            "rule",
            "when",
            "who",
            "how",
            "what",
            "which",
            "allowed",
            "required",
            "deadline",
            "threshold",
            "procedure",
            "under the",
            "does ",
            "if a",
            "if the",
            "can a",
            "can an",
            "can i",
            "can staff",
            "are fines",
            "is a",
            "is there",
            "explain",
        )
    )
    if personal_request and not general_policy_question:
        return {
            "route": "out_of_scope",
            "reason": "A fine waiver review needs a specific fine identifier.",
            "confidence": 0.8,
        }

    has_domain = any(domain in lower for domain in _POLICY_DOMAIN)
    if has_domain and (has_policy_marker or lower.endswith("?")):
        return {
            "route": "policy_question",
            "reason": "The request asks about library policy or rules rather than a specific fine record.",
            "confidence": 0.85,
        }

    if action_requested and "fine" in lower and fine_id is None:
        return {
            "route": "out_of_scope",
            "reason": "A fine waiver review needs a specific fine identifier.",
            "confidence": 0.7,
        }

    return {
        "route": "out_of_scope",
        "reason": "The request is outside library policy Q&A and fine waiver review.",
        "confidence": 0.8,
    }


def plan_waiver(message: str) -> dict[str, Any]:
    """Produce a deterministic read-only evidence plan for one fine."""

    fine_id = extract_fine_id(message)
    if fine_id is None:
        raise ValueError("fine_id is required for a waiver plan")
    queries = list(_DEFAULT_POLICY_QUERIES)
    lower = message.lower()
    if "closed" not in lower and "closure" not in lower:
        queries = queries  # planned policy checks are always evidence-based, not keyword-driven
    return {
        "fine_id": fine_id,
        "evidence_tools": ["get_fine", "get_loan", "get_member_summary", "get_library_hours"],
        "policy_queries": queries,
        "notes": "Collect fine, loan, member summary, and hours, then retrieve current waiver policy evidence.",
    }


def _citation_from_hit(hit: dict[str, Any]) -> dict[str, Any]:
    return {
        "document_id": hit["documentId"],
        "section": hit["section"],
        "effective_date": hit["effectiveDate"],
    }


def _resolve_citations(
    targets: list[str],
    available: dict[str, dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[str]]:
    citations: list[dict[str, Any]] = []
    missing: list[str] = []
    for target in targets:
        hit = available.get(target)
        if hit is None or hit.get("status") != "current":
            missing.append(target)
            continue
        citations.append(_citation_from_hit(hit))
    return citations, missing


def recommend_waiver(evidence: dict[str, Any]) -> dict[str, Any]:
    """Deterministic recommendation from synthetic evidence + retrieved policy hits."""

    fine: dict[str, Any] = evidence["fine"]
    loan: dict[str, Any] = evidence["loan"]
    member: dict[str, Any] = evidence["member_summary"]
    hours: dict[str, Any] = evidence["library_hours"]
    hits: list[dict[str, Any]] = evidence.get("policy_hits", [])
    available = {hit["chunkId"]: hit for hit in hits if hit.get("status") == "current"}

    fine_id = str(fine["fineId"])
    outstanding = float(fine["outstandingAmount"])
    reason_code = str(fine["reasonCode"])
    fine_status = str(fine["status"])

    def result(
        *,
        eligible: bool,
        decision: str,
        code: str,
        reason: str,
        amount: float,
        targets: list[str],
        rationale: str,
        risk_flags: list[str] | None = None,
        extra_missing: list[str] | None = None,
    ) -> dict[str, Any]:
        citations, missing = _resolve_citations(targets, available)
        missing_info = list(extra_missing or [])
        if missing:
            missing_info.extend(
                f"Required policy section {item} was not found in retrieved evidence." for item in missing
            )
        if eligible and missing:
            return {
                "eligible": False,
                "decision": "escalate",
                "reason_code": "INSUFFICIENT_POLICY_EVIDENCE",
                "reason": "Retrieval did not return the policy section needed to support a waiver draft.",
                "proposed_amount": 0,
                "citations": citations,
                "risk_flags": ["policy_evidence_missing"],
                "missing_information": missing_info,
                "rationale": f"Fine {fine_id} appears to qualify, but the supporting current policy section is missing; escalate instead of drafting.",
            }
        return {
            "eligible": eligible,
            "decision": decision,
            "reason_code": code,
            "reason": reason,
            "proposed_amount": amount,
            "citations": citations,
            "risk_flags": list(risk_flags or []),
            "missing_information": missing_info,
            "rationale": rationale,
        }

    if fine_status not in {"Open", "PartiallyPaid"}:
        return result(
            eligible=False,
            decision="deny",
            code="FINE_NOT_OPEN",
            reason="The fine is not open, so it cannot be waived again.",
            amount=0,
            targets=["FIN-WAIVER-2026#3.2"],
            rationale=f"Fine {fine_id} has status {fine_status}; paid, waived, and void fines cannot be waived.",
        )

    if member.get("standing") == "Restricted" or member.get("membershipStatus") != "Active":
        return result(
            eligible=False,
            decision="deny",
            code="MEMBER_RESTRICTED",
            reason="The member account is restricted or not active; supervisor review is required before any waiver.",
            amount=0,
            targets=["LOAN-RULES-2026#1.5", "FIN-WAIVER-2026#3.2"],
            rationale=f"Member {member.get('memberId')} has standing {member.get('standing')} and membership {member.get('membershipStatus')}; policy does not allow an automated draft.",
            risk_flags=["member_standing_restricted"],
        )

    if reason_code in {"LOST_ITEM", "DAMAGE"}:
        loan_section = "LOAN-RULES-2026#1.6" if reason_code == "LOST_ITEM" else "LOAN-RULES-2026#1.7"
        return result(
            eligible=False,
            decision="deny",
            code="NON_WAIVABLE_CHARGE",
            reason="Replacement and damage charges are not overdue fines and are not waivable under the fine waiver policy.",
            amount=0,
            targets=["FIN-WAIVER-2026#3.2", loan_section],
            rationale=f"Fine {fine_id} has reason code {reason_code}, which is explicitly excluded from fine waivers.",
            risk_flags=["non_waivable_charge"],
        )

    if reason_code == "EQUIPMENT_REPLACEMENT":
        return result(
            eligible=False,
            decision="deny",
            code="NON_WAIVABLE_EQUIPMENT",
            reason="Equipment replacement and late fees are not overdue fines and are not waivable under this workflow.",
            amount=0,
            targets=["LOAN-RULES-2026#1.8", "FIN-WAIVER-2026#3.2"],
            rationale=f"Fine {fine_id} is an equipment replacement charge; the Circulation and Loan Rules exclude it from overdue fine waivers.",
            risk_flags=["non_waivable_equipment"],
        )

    if outstanding > 100.0:
        return result(
            eligible=False,
            decision="escalate",
            code="ABOVE_DELEGATED_AUTHORITY",
            reason="The outstanding amount exceeds $100.00 and must be escalated to the Library Manager.",
            amount=0,
            targets=["FIN-WAIVER-2026#5.3", "APPROVAL-MATRIX-2026#1.4"],
            rationale=f"Fine {fine_id} has an outstanding balance of ${outstanding:.2f}, above the $100.00 delegated limit; no draft may be created.",
            risk_flags=["above_delegated_authority"],
        )

    assessed_on = str(fine["assessedOn"])
    library_closed = bool(hours.get("isClosed")) and str(hours.get("date")) == assessed_on
    if reason_code == "OVERDUE" and library_closed:
        flags = ["routine_waiver"] if outstanding <= 25.0 else ["senior_review_required"]
        return result(
            eligible=True,
            decision="recommend_waiver",
            code="LIBRARY_CLOSED",
            reason="The overdue fine was assessed on an official library closure day.",
            amount=outstanding,
            targets=["FIN-WAIVER-2026#4.2", "HOURS-CLOSURE-2026#2.1"],
            rationale=(
                f"Fine {fine_id} is an overdue fine assessed on {assessed_on}, which the official hours record marks closed "
                f"({hours.get('closureReason')}). Policy requires a full waiver of the ${outstanding:.2f} outstanding balance; "
                "supervisor approval is still required before execution."
            ),
            risk_flags=flags,
        )

    returned_on = loan.get("returnedOn")
    due_on = loan.get("dueOn")
    if returned_on is not None and due_on is not None and str(returned_on) <= str(due_on):
        flags = ["routine_waiver"] if outstanding <= 25.0 else ["senior_review_required"]
        return result(
            eligible=True,
            decision="recommend_waiver",
            code="FINE_ERROR",
            reason="The loan record shows the item was returned on or before its due date.",
            amount=outstanding,
            targets=["FIN-WAIVER-2026#4.3"],
            rationale=(
                f"Loan {loan.get('loanId')} was due on {due_on} and returned on {returned_on}, so the overdue fine {fine_id} "
                "was assessed in error and policy requires a full waiver; supervisor approval is still required."
            ),
            risk_flags=flags,
        )

    return result(
        eligible=False,
        decision="escalate",
        code="NO_ELIGIBLE_REASON",
        reason="No documented eligibility reason (closure day, assessment error, or hardship evidence) supports this waiver.",
        amount=0,
        targets=["FIN-WAIVER-2026#3.1"],
        rationale=(
            f"Fine {fine_id} was assessed on {assessed_on} (library was not closed that day) and the loan was not returned on time. "
            "No eligible reason is documented in the evidence, so the request should be denied or escalated for human review."
        ),
        risk_flags=["no_documented_eligibility_reason"],
        extra_missing=["Documented eligibility reason or supporting evidence from the member."],
    )


def parse_iso_date(value: str | None) -> date | None:
    if not value:
        return None
    return date.fromisoformat(value)


def compact_json(value: Any) -> str:
    return json.dumps(value, separators=(",", ":"), sort_keys=True)
