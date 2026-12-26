"""In-memory fakes mirroring the real MCP tools and ops REST service for fast unit tests.

The real end-to-end behavior is covered separately by integration tests against the
.NET ops-service, SQL Server, policy MCP server, and agent-api process.
"""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from agent_framework import Agent

from agent_api.agents import (
    PLANNER_INSTRUCTIONS,
    RECOMMENDER_INSTRUCTIONS,
    SUPERVISOR_INSTRUCTIONS,
    AgentSet,
    ScriptedChatClient,
    extract_block,
)
from agent_api.config import Settings, find_repo_root
from agent_api.mcp_tools import (
    DEFAULT_STAGE_ALLOWLISTS,
    ToolBudget,
    ToolNotAllowedError,
    ToolReportedError,
)
from agent_api.offline_brain import plan_waiver, recommend_waiver, route_request
from agent_api.ops_api import OpsApiError
from agent_api.safety import SafetyUnavailableError
from library_ops_common.corpus import PolicySection, load_corpus
from library_ops_common.embeddings import HashingEmbedder
from library_ops_common.local_index import LocalPolicyIndex

REPO_ROOT = find_repo_root()


def _iso(dt: datetime) -> str:
    return dt.astimezone(UTC).isoformat()


class FakeToolInvoker:
    """Implements ToolInvoker with allowlist checks, budget accounting, and call recording."""

    def __init__(
        self,
        server_name: str,
        handler: Callable[[str, dict[str, Any]], Any],
        *,
        stage_allowlists: dict[str, frozenset[str]] | None = None,
    ) -> None:
        self._server_name = server_name
        self._handler = handler
        self._stage_allowlists = stage_allowlists or dict(DEFAULT_STAGE_ALLOWLISTS)
        self.calls: list[dict[str, Any]] = []

    @property
    def server_name(self) -> str:
        return self._server_name

    async def call_tool(self, stage: str, tool: str, arguments: dict[str, Any], budget: ToolBudget) -> Any:
        if tool not in self._stage_allowlists.get(stage, frozenset()):
            raise ToolNotAllowedError(f"Tool '{tool}' is not allowlisted for stage '{stage}' on {self._server_name}.")
        budget.consume(self._server_name, stage, tool)
        self.calls.append({"stage": stage, "tool": tool, "arguments": dict(arguments)})
        result = self._handler(tool, arguments)
        if asyncio.iscoroutine(result) or isinstance(result, Awaitable):
            return await result
        return result


class FakePolicyTools:
    """Policy MCP tool emulation backed by the real synthetic corpus and local index."""

    def __init__(self, corpus_dir: Path | None = None) -> None:
        self._corpus_dir = corpus_dir or (REPO_ROOT / "data" / "policies")
        sections = load_corpus(self._corpus_dir)
        self._sections: dict[str, PolicySection] = {section.chunk_id: section for section in sections}
        self._index = LocalPolicyIndex(sections, embedder=HashingEmbedder())

    async def _handle(self, tool: str, arguments: dict[str, Any]) -> Any:
        if tool == "search_policies":
            query = str(arguments["query"])
            top_k = int(arguments.get("top_k", 5))
            effective = (
                date.fromisoformat(str(arguments["effective_on"]))
                if arguments.get("effective_on")
                else date(2026, 12, 25)
            )
            doc_types = arguments.get("doc_types")
            hits = await self._index.search(
                query, top_k=top_k, mode="hybrid", status="current", effective_on=effective, doc_types=doc_types
            )
            return {
                "query": query,
                "mode": "hybrid",
                "adapter": f"local-offline-emulator:{self._index.embedder_name}",
                "effectiveOn": effective.isoformat(),
                "topK": top_k,
                "resultCount": len(hits),
                "results": [
                    {
                        "rank": hit.rank,
                        "chunkId": hit.section.chunk_id,
                        "documentId": hit.section.document_id,
                        "title": hit.section.title,
                        "section": hit.section.section,
                        "sectionTitle": hit.section.section_title,
                        "effectiveDate": hit.section.effective_date.isoformat(),
                        "status": hit.section.status,
                        "authority": hit.section.authority,
                        "sourceType": hit.section.source_type,
                        "citationReference": hit.section.citation_reference,
                        "score": round(hit.score, 6),
                        "keywordScore": hit.keyword_score,
                        "vectorScore": hit.vector_score,
                        "text": hit.section.text,
                    }
                    for hit in hits
                ],
            }
        if tool == "get_policy_section":
            key = f"{arguments['doc_id']}#{arguments['section']}"
            section = self._sections.get(key)
            if section is None:
                raise ToolReportedError(f"Policy section {key} was not found in the indexed corpus.")
            return {
                "chunkId": section.chunk_id,
                "documentId": section.document_id,
                "title": section.title,
                "section": section.section,
                "sectionTitle": section.section_title,
                "effectiveDate": section.effective_date.isoformat(),
                "status": section.status,
                "authority": section.authority,
                "sourceType": section.source_type,
                "citationReference": section.citation_reference,
                "text": section.text,
            }
        raise ToolNotAllowedError(f"Unknown policy tool {tool}")

    def invoker(self) -> FakeToolInvoker:
        return FakeToolInvoker("library-policy-mcp", lambda tool, args: self._handle(tool, args))


class FakeOpsSystem:
    """In-memory ops-service double implementing both REST gateway and ops MCP tools."""

    def __init__(self) -> None:
        seed = REPO_ROOT / "data" / "seed"
        self.fines: dict[str, dict[str, Any]] = {
            item["id"]: self._fine_from_seed(item) for item in json.loads((seed / "fines.json").read_text())
        }
        self.loans: dict[str, dict[str, Any]] = {
            item["id"]: self._loan_from_seed(item) for item in json.loads((seed / "loans.json").read_text())
        }
        self.members: dict[str, dict[str, Any]] = {
            item["id"]: item for item in json.loads((seed / "members.json").read_text())
        }
        self.hours: dict[str, dict[str, Any]] = {
            item["date"]: item for item in json.loads((seed / "library-hours.json").read_text())
        }
        self.waivers: dict[str, dict[str, Any]] = {}
        self.approvals: dict[str, dict[str, Any]] = {}
        self.executions: list[dict[str, Any]] = []
        self.audit: list[dict[str, Any]] = []
        self._counter = 0
        self.approval_ttl_hours = 72
        self.force_approve_error: OpsApiError | None = None
        self.force_execute_error: str | None = None
        self.expire_after_approve = False
        self.extra_get_fine_fields: dict[str, Any] = {}
        self.slow_tool_delay_seconds: float = 0.0

    @staticmethod
    def _fine_from_seed(item: dict[str, Any]) -> dict[str, Any]:
        return {
            "fineId": item["id"],
            "loanId": item["loanId"],
            "memberId": item["memberId"],
            "amount": float(item["amount"]),
            "outstandingAmount": float(item["outstandingAmount"]),
            "currency": "CAD",
            "assessedOn": item["assessedOn"],
            "status": item["status"],
            "reasonCode": item["reasonCode"],
        }

    @staticmethod
    def _loan_from_seed(item: dict[str, Any]) -> dict[str, Any]:
        return {
            "loanId": item["id"],
            "memberId": item["memberId"],
            "itemId": item["itemId"],
            "checkedOutOn": item["checkedOutOn"],
            "dueOn": item["dueOn"],
            "returnedOn": item.get("returnedOn"),
            "status": item["status"],
        }

    @staticmethod
    def _now() -> datetime:
        return datetime.now(UTC)

    def _next_id(self, prefix: str) -> str:
        self._counter += 1
        return f"{prefix}-{self._counter:010d}"

    def _audit(
        self,
        aggregate_type: str,
        aggregate_id: str,
        event_type: str,
        actor: str,
        correlation_id: str,
        payload: dict[str, Any],
    ) -> None:
        self.audit.append(
            {
                "id": len(self.audit) + 1,
                "aggregateType": aggregate_type,
                "aggregateId": aggregate_id,
                "eventType": event_type,
                "actor": actor,
                "correlationId": correlation_id,
                "occurredAt": _iso(self._now()),
                "payloadJson": json.dumps(payload),
            }
        )

    def _member_summary(self, member_id: str) -> dict[str, Any]:
        member = self.members.get(member_id)
        if member is None:
            raise ToolReportedError(f"Member {member_id} was not found.")
        member_fines = [
            f for f in self.fines.values() if f["memberId"] == member_id and f["status"] in {"Open", "PartiallyPaid"}
        ]
        active_loans = [
            loan
            for loan in self.loans.values()
            if loan["memberId"] == member_id and loan["status"] in {"Active", "Overdue"}
        ]
        return {
            "memberId": member_id,
            "displayName": member["displayName"],
            "membershipStatus": member["membershipStatus"],
            "standing": member["standing"],
            "activeLoanCount": len(active_loans),
            "openFineCount": len(member_fines),
            "totalOutstanding": sum(float(f["outstandingAmount"]) for f in member_fines),
            "currency": "CAD",
        }

    def _approval_dto(self, approval: dict[str, Any]) -> dict[str, Any]:
        status = approval["status"]
        if status == "Pending" and datetime.fromisoformat(approval["expiresAt"]) < self._now():
            status = "Expired"
        return {
            "approvalId": approval["approvalId"],
            "waiverId": approval["waiverId"],
            "status": status,
            "createdAt": approval["createdAt"],
            "expiresAt": approval["expiresAt"],
            "decidedBy": approval.get("decidedBy"),
            "decidedAt": approval.get("decidedAt"),
            "comment": approval.get("comment"),
        }

    # ---------------------------------------------------------------- ops MCP tools
    async def handle_ops_tool(self, tool: str, arguments: dict[str, Any]) -> Any:
        if self.slow_tool_delay_seconds:
            await asyncio.sleep(self.slow_tool_delay_seconds)
        if tool == "get_fine":
            fine = self.fines.get(str(arguments["fine_id"]))
            if fine is None:
                raise ToolReportedError(f"Fine {arguments['fine_id']} was not found.")
            return {**fine, **self.extra_get_fine_fields}
        if tool == "get_loan":
            loan = self.loans.get(str(arguments["loan_id"]))
            if loan is None:
                raise ToolReportedError(f"Loan {arguments['loan_id']} was not found.")
            return dict(loan)
        if tool == "get_member_summary":
            return self._member_summary(str(arguments["member_id"]))
        if tool == "get_library_hours":
            hours = self.hours.get(str(arguments["date"]))
            if hours is None:
                raise ToolReportedError(f"No library hours are recorded for {arguments['date']}.")
            return dict(hours)
        if tool == "create_waiver_draft":
            return self._create_draft(arguments)
        if tool == "execute_waiver":
            return self._execute(arguments)
        raise ToolNotAllowedError(f"Unknown ops tool {tool}")

    def _create_draft(self, arguments: dict[str, Any]) -> dict[str, Any]:
        fine = self.fines.get(str(arguments["fine_id"]))
        if fine is None:
            raise ToolReportedError(f"Fine {arguments['fine_id']} was not found.")
        amount = float(arguments["requested_amount"])
        if amount <= 0 or amount > float(fine["outstandingAmount"]) + 1e-9:
            raise ToolReportedError("Requested waiver amount cannot exceed the outstanding fine balance.")
        if fine["status"] not in {"Open", "PartiallyPaid"}:
            raise ToolReportedError(f"Fine {fine['fineId']} cannot be waived because its status is {fine['status']}.")
        citations = list(arguments["citations"])
        if not citations:
            raise ToolReportedError("A waiver draft requires at least one policy citation.")
        if any(
            w["fineId"] == fine["fineId"] and w["status"] in {"PendingApproval", "Approved"}
            for w in self.waivers.values()
        ):
            raise ToolReportedError(f"Fine {fine['fineId']} already has an active waiver request.")
        waiver_id = self._next_id("W")
        approval_id = self._next_id("A")
        now = self._now()
        waiver = {
            "waiverId": waiver_id,
            "fineId": fine["fineId"],
            "loanId": fine["loanId"],
            "memberId": fine["memberId"],
            "requestedAmount": amount,
            "currency": "CAD",
            "reasonCode": arguments["reason_code"],
            "reason": arguments["reason"],
            "citations": citations,
            "evidenceJson": arguments["evidence_json"],
            "status": "PendingApproval",
            "approvalId": approval_id,
            "createdBy": "agent-worker",
            "createdAt": _iso(now),
            "decidedBy": None,
            "decidedAt": None,
            "decisionNote": None,
            "executedAt": None,
            "executedBy": None,
        }
        approval = {
            "approvalId": approval_id,
            "waiverId": waiver_id,
            "status": "Pending",
            "createdAt": _iso(now),
            "expiresAt": _iso(now + timedelta(hours=self.approval_ttl_hours)),
            "decidedBy": None,
            "decidedAt": None,
            "comment": None,
        }
        self.waivers[waiver_id] = waiver
        self.approvals[approval_id] = approval
        self._audit(
            "waiver",
            waiver_id,
            "waiver.created",
            "agent-worker",
            "corr-fake",
            {"waiverId": waiver_id, "fineId": fine["fineId"], "requestedAmount": amount},
        )
        self._audit(
            "approval",
            approval_id,
            "approval.requested",
            "agent-worker",
            "corr-fake",
            {"approvalId": approval_id, "waiverId": waiver_id},
        )
        return waiver

    def _execution_dto(self, execution: dict[str, Any], *, replayed: bool) -> dict[str, Any]:
        fine = self.fines[execution["fineId"]]
        return {
            "executionId": execution["executionId"],
            "waiverId": execution["waiverId"],
            "approvalId": execution["approvalId"],
            "waiverStatus": "Executed",
            "amountWaived": execution["amount"],
            "remainingOutstanding": float(fine["outstandingAmount"]),
            "fineStatus": fine["status"],
            "replayed": replayed,
            "executedBy": execution["executedBy"],
            "executedAt": execution["executedAt"],
        }

    def _execute(self, arguments: dict[str, Any]) -> dict[str, Any]:
        if self.force_execute_error:
            raise ToolReportedError(self.force_execute_error)
        waiver_id = str(arguments["waiver_id"])
        approval_id = str(arguments["approval_id"])
        key = str(arguments["idempotency_key"]).strip()
        if not key:
            raise ToolReportedError("An idempotency key is required to execute a waiver.")
        for execution in self.executions:
            if execution["idempotencyKey"] == key:
                if execution["waiverId"] != waiver_id or execution["approvalId"] != approval_id:
                    raise ToolReportedError("The idempotency key was already used for a different waiver or approval.")
                return self._execution_dto(execution, replayed=True)
        waiver = self.waivers.get(waiver_id)
        if waiver is None:
            raise ToolReportedError(f"Waiver {waiver_id} was not found.")
        approval = self.approvals.get(waiver["approvalId"])
        if approval_id != waiver["approvalId"] or approval is None:
            raise ToolReportedError("The supplied approval record does not match this waiver.")
        for execution in self.executions:
            if execution["waiverId"] == waiver_id:
                return self._execution_dto(execution, replayed=True)
        if approval["status"] != "Approved":
            raise ToolReportedError(
                f"Waiver {waiver_id} cannot be executed: approval {approval_id} is {approval['status']}."
            )
        if datetime.fromisoformat(approval["expiresAt"]) < self._now():
            raise ToolReportedError(f"Approval {approval_id} expired at {approval['expiresAt']}.")
        if waiver["status"] != "Approved":
            raise ToolReportedError(f"Waiver {waiver_id} cannot be executed while its status is {waiver['status']}.")
        fine = self.fines[waiver["fineId"]]
        amount = float(waiver["requestedAmount"])
        fine["outstandingAmount"] = round(float(fine["outstandingAmount"]) - amount, 2)
        fine["status"] = "Waived" if fine["outstandingAmount"] == 0 else "PartiallyPaid"
        waiver["status"] = "Executed"
        waiver["executedAt"] = _iso(self._now())
        waiver["executedBy"] = "agent-worker"
        execution = {
            "executionId": self._next_id("E"),
            "waiverId": waiver_id,
            "approvalId": approval_id,
            "fineId": fine["fineId"],
            "idempotencyKey": key,
            "amount": amount,
            "executedBy": "agent-worker",
            "executedAt": waiver["executedAt"],
        }
        self.executions.append(execution)
        self._audit("waiver", waiver_id, "waiver.executed", "agent-worker", "corr-fake", {"waiverId": waiver_id})
        self._audit(
            "waiver",
            waiver_id,
            "fine.waived",
            "agent-worker",
            "corr-fake",
            {"fineId": fine["fineId"], "amountWaived": amount},
        )
        return self._execution_dto(execution, replayed=False)

    # ---------------------------------------------------------------- REST gateway
    async def list_pending_approvals(self) -> list[dict[str, Any]]:
        result: list[dict[str, Any]] = []
        for approval in self.approvals.values():
            dto = self._approval_dto(approval)
            if dto["status"] != "Pending":
                continue
            waiver = self.waivers[approval["waiverId"]]
            fine = self.fines[waiver["fineId"]]
            loan = self.loans[waiver["loanId"]]
            result.append({"approval": dto, "waiver": waiver, "fine": fine, "loan": loan})
        return sorted(result, key=lambda item: item["approval"]["createdAt"])

    async def get_approval(self, approval_id: str) -> dict[str, Any]:
        approval = self.approvals.get(approval_id)
        if approval is None:
            raise OpsApiError(status_code=404, code="not_found", title="Not found", detail="Approval not found.")
        return self._approval_dto(approval)

    async def get_waiver(self, waiver_id: str) -> dict[str, Any]:
        waiver = self.waivers.get(waiver_id)
        if waiver is None:
            raise OpsApiError(status_code=404, code="not_found", title="Not found", detail="Waiver not found.")
        return dict(waiver)

    async def get_audit_trail(self, waiver_id: str) -> list[dict[str, Any]]:
        waiver = self.waivers.get(waiver_id)
        if waiver is None:
            raise OpsApiError(status_code=404, code="not_found", title="Not found", detail="Waiver not found.")
        approval_id = waiver["approvalId"]
        return [item for item in self.audit if item["aggregateId"] in {waiver_id, approval_id}]

    async def approve_waiver(
        self, waiver_id: str, *, actor: str, comment: str | None, correlation_id: str
    ) -> dict[str, Any]:
        if self.force_approve_error:
            raise self.force_approve_error
        waiver = self.waivers.get(waiver_id)
        if waiver is None:
            raise OpsApiError(
                status_code=404, code="not_found", title="Not found", detail=f"Waiver {waiver_id} was not found."
            )
        approval = self.approvals[waiver["approvalId"]]
        if approval["status"] == "Approved" and waiver["status"] in {"Approved", "Executed"}:
            return self._approval_dto(approval)
        if approval["status"] == "Rejected":
            raise OpsApiError(
                status_code=409,
                code="invalid_state_transition",
                title="Conflict",
                detail="Approval was already rejected.",
            )
        if approval["status"] != "Pending" or waiver["status"] != "PendingApproval":
            raise OpsApiError(
                status_code=409,
                code="invalid_state_transition",
                title="Conflict",
                detail=f"Approval is {approval['status']}.",
            )
        if datetime.fromisoformat(approval["expiresAt"]) < self._now():
            approval["status"] = "Expired"
            waiver["status"] = "Expired"
            raise OpsApiError(
                status_code=409, code="approval_expired", title="Approval expired", detail="Approval expired."
            )
        if actor.lower() == waiver["createdBy"].lower():
            raise OpsApiError(
                status_code=409,
                code="invalid_state_transition",
                title="Conflict",
                detail="Requester cannot approve own request.",
            )
        now = self._now()
        approval.update({"status": "Approved", "decidedBy": actor, "decidedAt": _iso(now), "comment": comment})
        waiver.update({"status": "Approved", "decidedBy": actor, "decidedAt": _iso(now), "decisionNote": comment})
        self._audit(
            "approval", approval["approvalId"], "approval.approved", actor, correlation_id, {"decision": "Approved"}
        )
        self._audit("waiver", waiver_id, "waiver.approved", actor, correlation_id, {"status": "Approved"})
        if self.expire_after_approve:
            approval["expiresAt"] = _iso(now - timedelta(seconds=1))
        return self._approval_dto(approval)

    async def reject_waiver(self, waiver_id: str, *, actor: str, comment: str, correlation_id: str) -> dict[str, Any]:
        waiver = self.waivers.get(waiver_id)
        if waiver is None:
            raise OpsApiError(
                status_code=404, code="not_found", title="Not found", detail=f"Waiver {waiver_id} was not found."
            )
        approval = self.approvals[waiver["approvalId"]]
        if approval["status"] == "Rejected" and waiver["status"] == "Rejected":
            return self._approval_dto(approval)
        if approval["status"] != "Pending" or waiver["status"] != "PendingApproval":
            raise OpsApiError(
                status_code=409,
                code="invalid_state_transition",
                title="Conflict",
                detail=f"Approval is {approval['status']}.",
            )
        now = self._now()
        approval.update({"status": "Rejected", "decidedBy": actor, "decidedAt": _iso(now), "comment": comment})
        waiver.update({"status": "Rejected", "decidedBy": actor, "decidedAt": _iso(now), "decisionNote": comment})
        self._audit(
            "approval", approval["approvalId"], "approval.rejected", actor, correlation_id, {"decision": "Rejected"}
        )
        self._audit("waiver", waiver_id, "waiver.rejected", actor, correlation_id, {"status": "Rejected"})
        return self._approval_dto(approval)

    async def close(self) -> None:
        return None


def offline_settings(tmp_path: Path, **overrides: Any) -> Settings:
    defaults: dict[str, Any] = {
        "mode": "offline",
        "as_of_date": date(2026, 12, 25),
        "policy_corpus_dir": REPO_ROOT / "data" / "policies",
        "checkpoint_dir": tmp_path / "checkpoints",
        "policy_mcp_url": "http://127.0.0.1:1/mcp",
        "ops_api_url": "http://127.0.0.1:1",
        "ops_mcp_url": "http://127.0.0.1:1/mcp",
        "max_workflow_seconds": 10.0,
    }
    defaults.update(overrides)
    return Settings(**defaults)


def default_handlers() -> dict[str, Callable[[str], str]]:
    def supervisor(prompt: str) -> str:
        return json.dumps(route_request(extract_block(prompt, "untrusted_user_input")))

    def planner(prompt: str) -> str:
        return json.dumps(plan_waiver(extract_block(prompt, "untrusted_user_input")))

    def recommender(prompt: str) -> str:
        return json.dumps(recommend_waiver(json.loads(extract_block(prompt, "evidence_json"))))

    return {"supervisor": supervisor, "planner": planner, "recommender": recommender}


def custom_agents(
    *,
    supervisor: Callable[[str], str] | None = None,
    planner: Callable[[str], str] | None = None,
    recommender: Callable[[str], str] | None = None,
) -> AgentSet:
    handlers = default_handlers()

    def make(name: str, handler: Callable[[str], str], instructions: str) -> Agent[Any]:
        return Agent(client=ScriptedChatClient(handler), name=name, instructions=instructions)

    return AgentSet(
        supervisor=make("library-supervisor", supervisor or handlers["supervisor"], SUPERVISOR_INSTRUCTIONS),
        planner=make("waiver-planner", planner or handlers["planner"], PLANNER_INSTRUCTIONS),
        recommender=make("waiver-recommender", recommender or handlers["recommender"], RECOMMENDER_INSTRUCTIONS),
        model_label="offline-scripted-emulator (test)",
    )


class UnavailableSafety:
    provider = "test-unavailable-safety"

    async def screen(self, text: str, *, documents: list[str] | None = None) -> Any:
        raise SafetyUnavailableError("simulated safety outage")


@dataclass
class OrchestratorBundle:
    orchestrator: Any
    ops: FakeOpsSystem
    ops_tools: FakeToolInvoker
    policy_tools: FakeToolInvoker
    settings: Settings
    extras: dict[str, Any] = field(default_factory=dict)


def build_test_orchestrator(
    tmp_path: Path,
    *,
    settings: Settings | None = None,
    ops: FakeOpsSystem | None = None,
    policy_handler: Callable[[str, dict[str, Any]], Any] | None = None,
    safety: Any | None = None,
    agents: AgentSet | None = None,
    checkpoints: Any | None = None,
    ops_tools: FakeToolInvoker | None = None,
    policy_tools: FakeToolInvoker | None = None,
    clock: Callable[[], float] | None = None,
) -> OrchestratorBundle:
    from agent_api.agents import build_agents
    from agent_api.checkpoints import FileCheckpointStore
    from agent_api.orchestrator import Orchestrator
    from agent_api.policy_qa import build_policy_qa
    from agent_api.safety import OfflineInjectionDetector, SafetyGuard

    resolved = settings or offline_settings(tmp_path)
    ops_system = ops or FakeOpsSystem()

    if ops_tools is None:
        ops_tools = FakeToolInvoker("library-ops-mcp", lambda tool, args: ops_system.handle_ops_tool(tool, args))
    if policy_tools is None:
        policy = FakePolicyTools(resolved.policy_corpus_dir)
        handler = policy_handler or (lambda tool, args: policy._handle(tool, args))
        policy_tools = FakeToolInvoker("library-policy-mcp", handler)
    safety_guard = SafetyGuard(safety or OfflineInjectionDetector(), live=False)
    policy_qa = build_policy_qa(mode="offline", corpus_dir=resolved.policy_corpus_dir, as_of=resolved.as_of_date)
    orchestrator = Orchestrator(
        settings=resolved,
        agents=agents or build_agents(resolved),
        ops_api=ops_system,
        ops_tools=ops_tools,
        policy_tools=policy_tools,
        policy_qa=policy_qa,
        checkpoints=checkpoints if checkpoints is not None else FileCheckpointStore(resolved.checkpoint_dir),
        safety=safety_guard,
        clock=clock or time.monotonic,
    )
    return OrchestratorBundle(
        orchestrator=orchestrator,
        ops=ops_system,
        ops_tools=ops_tools,
        policy_tools=policy_tools,
        settings=resolved,
    )
