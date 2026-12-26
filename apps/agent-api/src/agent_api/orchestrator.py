"""Supervisor routing, governed fine-waiver workflow, policy Q&A, checkpoints, and resume.

The fine waiver workflow is an explicit, checkpointed graph (intake -> route -> plan ->
read-only evidence -> recommendation -> draft -> approval boundary -> approved execution)
orchestrated with Microsoft Agent Framework agents for routing, planning, and
recommendation, and official MCP clients for every tool call. No model output can set
approval state: the .NET service and database enforce approval, expiry, and idempotency.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from datetime import UTC, datetime
from typing import Any

from agent_api.agents import (
    AgentSet,
    ModelBudgetExceededError,
    ModelCallBudget,
    ModelOutputError,
    parse_json_model,
    planner_prompt,
    recommender_prompt,
    run_agent_text,
    run_structured_agent,
    supervisor_prompt,
)
from agent_api.checkpoints import CheckpointStore
from agent_api.config import Settings
from agent_api.errors import (
    InvalidDecisionError,
    RoleNotAllowedError,
    WaiverDecisionConflictError,
    WorkflowFailure,
    WorkflowNotFoundError,
    WorkflowTimeoutError,
)
from agent_api.events import EventType, SseEvent, serialize_event_data
from agent_api.mcp_tools import (
    ToolBudget,
    ToolBudgetExceededError,
    ToolError,
    ToolInvoker,
    ToolReportedError,
    ToolTimeoutError,
)
from agent_api.models import (
    ApprovalOutcome,
    Checkpoint,
    CitationRef,
    CitationView,
    ExecutionView,
    RouteDecision,
    RunView,
    WaiverPlan,
    WaiverRecommendation,
)
from agent_api.ops_api import OpsApiError, OpsGateway
from agent_api.policy_qa import CorpusValidator, PolicyQa
from agent_api.safety import SafetyGuard, SafetyUnavailableError, SafetyVerdict

LOGGER = logging.getLogger("agent_api.orchestrator")

DEMO_ROLE_ACTORS: dict[str, str] = {
    "staff": "staff-demo-1",
    "supervisor": "supervisor-demo-1",
}

OUT_OF_SCOPE_MESSAGE = (
    "I can help with library policy questions or review a specific overdue fine waiver request "
    "(include a fine id such as F-1042). That request is outside what this assistant can do."
)
POLICY_REFUSAL_FALLBACK = (
    "I could not find a current library policy section that answers this question. "
    "Please rephrase or contact Access Services."
)


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


def _safe_text(value: object, limit: int = 300) -> str:
    return str(value).replace("\n", " ").strip()[:limit]


async def _noop_emit(_event: SseEvent) -> None:
    return None


class _SafetyBlocked(Exception):
    def __init__(self, verdict: SafetyVerdict, stage: str) -> None:
        super().__init__(verdict.reason)
        self.verdict = verdict
        self.stage = stage


class RunRecorder:
    """Assigns monotonic sequence numbers and pushes SSE events to a callback."""

    def __init__(
        self,
        run_id: str,
        emit_callback: Callable[[SseEvent], Awaitable[None]],
        *,
        start_sequence: int = 0,
        max_events: int = 250,
    ) -> None:
        self.run_id = run_id
        self._emit_callback = emit_callback
        self._sequence = start_sequence
        self._max_events = max_events
        self.events: list[SseEvent] = []

    async def emit(self, event_type: str, data: dict[str, Any]) -> SseEvent:
        if len(self.events) >= self._max_events:
            raise WorkflowFailure("The event limit for this run was exceeded. No further action was taken.")
        self._sequence += 1
        event = SseEvent(event=event_type, run_id=self.run_id, sequence=self._sequence, data=serialize_event_data(data))
        self.events.append(event)
        await self._emit_callback(event)
        return event

    def public_events(self) -> list[dict[str, Any]]:
        return [json.loads(event.model_dump_json()) for event in self.events]


def _last_sequence(events: list[dict[str, Any]]) -> int:
    sequences = [int(item.get("sequence", 0)) for item in events if isinstance(item, dict)]
    return max(sequences) if sequences else 0


class Orchestrator:
    """BFF orchestration service shared by SSE chat runs and approval endpoints."""

    def __init__(
        self,
        *,
        settings: Settings,
        agents: AgentSet,
        ops_api: OpsGateway,
        ops_tools: ToolInvoker,
        policy_tools: ToolInvoker,
        policy_qa: PolicyQa,
        checkpoints: CheckpointStore,
        safety: SafetyGuard,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._settings = settings
        self._agents = agents
        self._ops_api = ops_api
        self._ops_tools = ops_tools
        self._policy_tools = policy_tools
        self._policy_qa = policy_qa
        self._checkpoints = checkpoints
        self._safety = safety
        self._clock = clock
        self._corpus_validator = CorpusValidator(settings.policy_corpus_dir, settings.as_of_date)

    @property
    def settings(self) -> Settings:
        return self._settings

    @property
    def model_label(self) -> str:
        return self._agents.model_label

    @property
    def safety_provider(self) -> str:
        return self._safety.provider

    @property
    def policy_answer_source(self) -> str:
        return self._policy_qa.answer_source

    async def close(self) -> None:
        closer = getattr(self._ops_api, "close", None)
        if closer is not None:
            maybe = closer()
            if asyncio.iscoroutine(maybe):
                await maybe

    # ------------------------------------------------------------------ streaming chat
    async def stream_chat(
        self, message: str, *, role: str, correlation_id: str | None = None
    ) -> AsyncIterator[SseEvent]:
        role = self._normalize_role(role)
        run_id = "run-" + uuid.uuid4().hex[:12]
        correlation = (correlation_id or "").strip() or f"corr-{run_id}"
        queue: asyncio.Queue[SseEvent | None] = asyncio.Queue()

        async def push(event: SseEvent) -> None:
            await queue.put(event)

        async def runner() -> None:
            try:
                await self._run_chat(run_id, message, role, correlation, push)
            except Exception:  # pragma: no cover - defensive last resort; _run_chat already emits safe failures
                LOGGER.exception("Unhandled workflow error run_id=%s", run_id)
                await queue.put(
                    SseEvent(
                        event=EventType.RUN_FAILED,
                        run_id=run_id,
                        sequence=1,
                        data={"status": "failed", "error": "An internal error occurred. No action was taken."},
                    )
                )
            finally:
                await queue.put(None)

        task = asyncio.create_task(runner())
        try:
            while True:
                item = await queue.get()
                if item is None:
                    break
                yield item
        finally:
            await task

    async def _run_chat(
        self,
        run_id: str,
        message: str,
        role: str,
        correlation_id: str,
        emit: Callable[[SseEvent], Awaitable[None]],
    ) -> None:
        recorder = RunRecorder(run_id, emit)
        now = _now_iso()
        checkpoint = Checkpoint(
            run_id=run_id,
            status="running",
            message=message,
            created_at=now,
            updated_at=now,
            updated_at_epoch=time.time(),
            correlation_id=correlation_id,
            role=role,
        )
        await self._checkpoints.save(checkpoint)
        deadline = self._clock() + self._settings.max_workflow_seconds
        model_budget = ModelCallBudget(self._settings.max_model_calls_per_run)

        try:
            await recorder.emit(
                EventType.RUN_STARTED,
                {
                    "role": role,
                    "demo_identity": True,
                    "mode": self._settings.mode,
                    "model_label": self._agents.model_label,
                    "safety_provider": self._safety.provider,
                    "as_of_date": self._settings.as_of_date.isoformat(),
                },
            )
            stripped = message.strip()
            if not stripped or len(stripped) > self._settings.max_message_chars:
                await self._fail_chat(
                    checkpoint,
                    recorder,
                    f"Message must be between 1 and {self._settings.max_message_chars} characters. No action was taken.",
                )
                return

            verdict, safety_unavailable = await self._screen(stripped, stage="user_input")
            if verdict is not None:
                await recorder.emit(
                    EventType.SAFETY_SCREENED,
                    {
                        "stage": "user_input",
                        "allowed": verdict.allowed,
                        "provider": verdict.provider,
                        "categories": list(verdict.categories),
                    },
                )
                if not verdict.allowed:
                    await self._block_chat(checkpoint, recorder, "user_input", verdict)
                    return
            else:
                assert safety_unavailable
                await recorder.emit(
                    EventType.SAFETY_DEGRADED,
                    {
                        "stage": "user_input",
                        "provider": self._safety.provider,
                        "effect": "write workflows fail closed; read-only policy questions continue with degradation recorded",
                    },
                )

            self._ensure_deadline(deadline)
            try:
                decision = await run_structured_agent(
                    self._agents.supervisor,
                    supervisor_prompt(stripped),
                    RouteDecision,
                    model_budget,
                    role="supervisor",
                )
            except ModelOutputError:
                await self._fail_chat(
                    checkpoint,
                    recorder,
                    "The assistant could not determine a valid route for this request. No tools were called and no action was taken.",
                )
                return

            checkpoint.route = decision.route
            await recorder.emit(
                EventType.ROUTE_SELECTED,
                {
                    "route": decision.route,
                    "reason": decision.reason,
                    "confidence": decision.confidence,
                    "by": self._agents.model_label,
                },
            )

            if decision.route == "out_of_scope":
                await self._complete_chat(
                    checkpoint,
                    recorder,
                    status="out_of_scope",
                    data={
                        "status": "out_of_scope",
                        "message": OUT_OF_SCOPE_MESSAGE,
                        "answer": OUT_OF_SCOPE_MESSAGE,
                        "answer_source": self._agents.model_label,
                        "citations": [],
                        "tools_used": [],
                        "safety_degraded": safety_unavailable,
                    },
                )
                return

            if decision.route == "policy_question":
                await self._handle_policy_question(checkpoint, recorder, stripped, deadline, safety_unavailable)
                return

            if safety_unavailable:
                await self._fail_chat(
                    checkpoint,
                    recorder,
                    "Safety screening is unavailable, so the waiver workflow stopped without creating a draft or changing any balance.",
                )
                return

            await self._handle_fine_waiver(checkpoint, recorder, stripped, deadline, model_budget)
        except _SafetyBlocked as blocked:
            await self._block_chat(checkpoint, recorder, blocked.stage, blocked.verdict)
        except WorkflowTimeoutError as exc:
            await self._fail_chat(checkpoint, recorder, str(exc))
        except ModelBudgetExceededError:
            await self._fail_chat(
                checkpoint, recorder, "The run exceeded its model call budget. No further action was taken."
            )
        except ToolBudgetExceededError:
            await self._fail_chat(
                checkpoint, recorder, "The run exceeded its tool call budget. No further action was taken."
            )
        except ToolTimeoutError:
            await self._fail_chat(checkpoint, recorder, "A required library tool timed out. No action was taken.")
        except ToolError:
            await self._fail_chat(checkpoint, recorder, "A required library tool call failed. No action was taken.")
        except WorkflowFailure as exc:
            await self._fail_chat(checkpoint, recorder, str(exc))
        except Exception:
            LOGGER.exception("Unhandled workflow error run_id=%s", run_id)
            await self._fail_chat(checkpoint, recorder, "An internal error occurred. No action was taken.")

    # ------------------------------------------------------------------ policy Q&A
    async def _handle_policy_question(
        self,
        checkpoint: Checkpoint,
        recorder: RunRecorder,
        message: str,
        deadline: float,
        safety_degraded: bool,
    ) -> None:
        self._ensure_deadline(deadline)
        budget = ToolBudget(self._settings.max_tool_calls_per_run)
        try:
            answer = await self._policy_qa.answer(
                message,
                tools=self._policy_tools,
                budget=budget,
                correlation_id=checkpoint.correlation_id,
            )
        except ToolTimeoutError:
            await self._fail_chat(checkpoint, recorder, "Policy search timed out. No answer was generated.")
            return
        except ToolError:
            await self._fail_chat(checkpoint, recorder, "Policy retrieval failed. No answer was generated.")
            return

        if answer.answered and answer.answer:
            verdict, unavailable = await self._screen(answer.answer, stage="policy_answer")
            if unavailable:
                await recorder.emit(
                    EventType.SAFETY_DEGRADED,
                    {
                        "stage": "policy_answer",
                        "provider": self._safety.provider,
                        "effect": "read-only policy answer continues in degraded safety mode",
                    },
                )
                safety_degraded = True
            elif verdict is not None and not verdict.allowed:
                await recorder.emit(
                    EventType.SAFETY_SCREENED,
                    {
                        "stage": "policy_answer",
                        "allowed": False,
                        "provider": verdict.provider,
                        "categories": list(verdict.categories),
                    },
                )
                raise _SafetyBlocked(verdict, "policy_answer")
            elif verdict is not None:
                await recorder.emit(
                    EventType.SAFETY_SCREENED,
                    {
                        "stage": "policy_answer",
                        "allowed": True,
                        "provider": verdict.provider,
                        "categories": [],
                    },
                )

        for call in budget.history:
            await recorder.emit(
                EventType.TOOL_CALLED,
                {
                    "tool": call["tool"],
                    "server": call["server"],
                    "stage": call["stage"],
                    "ok": True,
                    "arguments": {},
                },
            )
        if answer.invalid_citations:
            await recorder.emit(EventType.CITATION_INVALID, {"citations": answer.invalid_citations})
        citation_json = [citation.model_dump(mode="json") for citation in answer.citations]
        if answer.answered and answer.citations:
            await recorder.emit(
                EventType.CITATION_VALIDATED,
                {"count": len(answer.citations), "citations": citation_json, "validator": "committed-current-corpus"},
            )

        answered = answer.answered and bool(answer.citations)
        final_answer = answer.answer if answered else (answer.answer or POLICY_REFUSAL_FALLBACK)
        data: dict[str, Any] = {
            "status": "answered" if answered else "refused",
            "answer": final_answer,
            "citations": citation_json if answered else [],
            "answer_source": answer.answer_source,
            "tools_used": budget.history,
            "safety_degraded": safety_degraded,
            "degraded": safety_degraded or answer.degraded,
            "refusal_reason": None if answered else (answer.refusal_reason or "insufficient_grounding_or_unanswerable"),
        }
        await self._complete_chat(checkpoint, recorder, status="answered" if answered else "refused", data=data)

    # ------------------------------------------------------------------ fine waiver graph
    async def _handle_fine_waiver(
        self,
        checkpoint: Checkpoint,
        recorder: RunRecorder,
        message: str,
        deadline: float,
        model_budget: ModelCallBudget,
    ) -> None:
        self._ensure_deadline(deadline)
        try:
            plan = await run_structured_agent(
                self._agents.planner,
                planner_prompt(message),
                WaiverPlan,
                model_budget,
                role="planner",
            )
        except ModelOutputError:
            await self._fail_chat(
                checkpoint,
                recorder,
                "The assistant could not produce a valid evidence plan. No tools were called and no draft was created.",
            )
            return

        checkpoint.fine_id = plan.fine_id
        await recorder.emit(
            EventType.PLAN_CREATED,
            {
                "fine_id": plan.fine_id,
                "evidence_tools": plan.evidence_tools,
                "policy_queries": plan.policy_queries,
                "notes": plan.notes,
            },
        )

        tool_budget = ToolBudget(self._settings.max_tool_calls_per_run)
        try:
            fine = await self._call_tool(
                recorder, self._ops_tools, "waiver_read", "get_fine", {"fine_id": plan.fine_id}, tool_budget, deadline
            )
            await self._screen_tool_content(fine, stage="tool_output:get_fine", budget=tool_budget)
            self._ensure_mapping(
                fine, ("fineId", "loanId", "memberId", "assessedOn", "status", "reasonCode", "outstandingAmount")
            )

            loan = await self._call_tool(
                recorder, self._ops_tools, "waiver_read", "get_loan", {"loan_id": fine["loanId"]}, tool_budget, deadline
            )
            await self._screen_tool_content(loan, stage="tool_output:get_loan", budget=tool_budget)
            self._ensure_mapping(loan, ("loanId", "memberId", "dueOn", "status"))

            member = await self._call_tool(
                recorder,
                self._ops_tools,
                "waiver_read",
                "get_member_summary",
                {"member_id": fine["memberId"]},
                tool_budget,
                deadline,
            )
            await self._screen_tool_content(member, stage="tool_output:get_member_summary", budget=tool_budget)
            self._ensure_mapping(member, ("memberId", "standing", "membershipStatus"))

            hours = await self._call_tool(
                recorder,
                self._ops_tools,
                "waiver_read",
                "get_library_hours",
                {"date": fine["assessedOn"]},
                tool_budget,
                deadline,
            )
            await self._screen_tool_content(hours, stage="tool_output:get_library_hours", budget=tool_budget)
            self._ensure_mapping(hours, ("date", "isClosed"))

            policy_hits = await self._collect_policy_evidence(recorder, plan.policy_queries, tool_budget, deadline)
        except ToolReportedError as exc:
            await self._complete_chat(
                checkpoint,
                recorder,
                status="no_action",
                save_status="no_action",
                data={
                    "status": "no_action",
                    "decision": "evidence_unavailable",
                    "message": f"The library record could not be reviewed: {_safe_text(exc)} No draft was created and no balance changed.",
                    "citations": [],
                    "tools_used": tool_budget.history,
                },
            )
            return

        evidence: dict[str, Any] = {
            "fine": fine,
            "loan": loan,
            "member_summary": member,
            "library_hours": hours,
            "policy_hits": policy_hits,
        }
        available_hits = {str(hit["chunkId"]): hit for hit in policy_hits if isinstance(hit, dict) and "chunkId" in hit}

        self._ensure_deadline(deadline)
        base_prompt = recommender_prompt(evidence)
        recommendation: WaiverRecommendation | None = None
        repair_message = ""
        for attempt in range(2):
            prompt = (
                base_prompt
                if attempt == 0
                else (
                    f"{base_prompt}\n\nYour previous response was invalid: {repair_message}\n"
                    "Return only the WaiverRecommendation JSON object that fixes the issue."
                )
            )
            try:
                text = await run_agent_text(self._agents.recommender, prompt, model_budget, role="recommender")
                candidate = parse_json_model(text, WaiverRecommendation)
                semantic_errors = self._validate_recommendation_semantics(candidate, evidence, available_hits)
                if semantic_errors:
                    raise ModelOutputError(
                        "semantic validation failed: " + "; ".join(semantic_errors),
                        public_message="; ".join(semantic_errors[:4]),
                    )
                recommendation = candidate
                break
            except ModelOutputError as exc:
                repair_message = exc.public_message
                if attempt == 0:
                    continue
                await self._fail_chat(
                    checkpoint,
                    recorder,
                    "The assistant could not produce a valid recommendation with verified citations. No draft was created and no balance changed.",
                )
                return
        if recommendation is None:
            await self._fail_chat(
                checkpoint,
                recorder,
                "The assistant could not produce a valid recommendation. No draft was created and no balance changed.",
            )
            return

        citation_views, citation_errors = self._citation_views(recommendation.citations, available_hits)
        if citation_errors:
            await self._fail_chat(
                checkpoint,
                recorder,
                "The assistant could not produce verified policy citations. No draft was created and no balance changed.",
            )
            return
        citation_json = [view.model_dump(mode="json") for view in citation_views]
        checkpoint.recommendation = recommendation.model_dump(mode="json")
        checkpoint.citations = citation_json
        await recorder.emit(
            EventType.RECOMMENDATION_READY,
            {
                "eligible": recommendation.eligible,
                "decision": recommendation.decision,
                "reason_code": recommendation.reason_code,
                "reason": recommendation.reason,
                "proposed_amount": recommendation.proposed_amount,
                "risk_flags": recommendation.risk_flags,
                "missing_information": recommendation.missing_information,
                "rationale": recommendation.rationale,
                "citations": citation_json,
            },
        )
        if citation_views:
            await recorder.emit(
                EventType.CITATION_VALIDATED,
                {
                    "count": len(citation_views),
                    "citations": citation_json,
                    "validator": "retrieved-current-hits+committed-corpus",
                },
            )

        if recommendation.decision != "recommend_waiver":
            if recommendation.decision == "escalate":
                message_out = f"{recommendation.reason} Escalated to the Library Manager; no draft was created and no balance changed."
            else:
                message_out = f"{recommendation.reason} No draft was created and no balance changed."
            await self._complete_chat(
                checkpoint,
                recorder,
                status="no_action",
                save_status="no_action",
                data={
                    "status": "no_action",
                    "decision": recommendation.decision,
                    "message": message_out,
                    "recommendation": recommendation.model_dump(mode="json"),
                    "citations": citation_json,
                    "tools_used": tool_budget.history,
                },
            )
            return

        evidence_snapshot = {"fine": fine, "loan": loan, "member_summary": member, "library_hours": hours}
        evidence_json = json.dumps(evidence_snapshot, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
        if len(evidence_json) > 20_000:
            await self._fail_chat(
                checkpoint, recorder, "The evidence snapshot exceeded its size limit. No draft was created."
            )
            return

        draft_arguments: dict[str, Any] = {
            "fine_id": plan.fine_id,
            "requested_amount": recommendation.proposed_amount,
            "reason_code": recommendation.reason_code,
            "reason": recommendation.reason,
            "citations": [
                {"documentId": ref.document_id, "section": ref.section, "effectiveDate": ref.effective_date.isoformat()}
                for ref in recommendation.citations
            ],
            "evidence_json": evidence_json,
        }
        try:
            draft = await self._call_tool(
                recorder, self._ops_tools, "waiver_draft", "create_waiver_draft", draft_arguments, tool_budget, deadline
            )
        except ToolReportedError as exc:
            await self._complete_chat(
                checkpoint,
                recorder,
                status="no_action",
                save_status="no_action",
                data={
                    "status": "no_action",
                    "decision": "draft_rejected",
                    "message": f"The operations service rejected the waiver draft: {_safe_text(exc)} No balance changed.",
                    "tools_used": tool_budget.history,
                },
            )
            return

        self._ensure_mapping(draft, ("waiverId", "approvalId", "status"))
        if draft.get("status") != "PendingApproval":
            await self._fail_chat(
                checkpoint, recorder, "The draft was not created in a pending state. No balance changed."
            )
            return

        waiver_id = str(draft["waiverId"])
        approval_id = str(draft["approvalId"])
        await recorder.emit(
            EventType.DRAFT_CREATED,
            {
                "waiver_id": waiver_id,
                "approval_id": approval_id,
                "fine_id": plan.fine_id,
                "requested_amount": recommendation.proposed_amount,
                "status": "PendingApproval",
                "draft_only": True,
                "balance_changed": False,
            },
        )

        checkpoint.status = "awaiting_approval"
        checkpoint.route = "fine_waiver"
        checkpoint.fine_id = plan.fine_id
        checkpoint.waiver_id = waiver_id
        checkpoint.approval_id = approval_id
        checkpoint.idempotency_key = f"wf-exec-{waiver_id}-{uuid.uuid4().hex[:8]}"
        checkpoint.error = None
        await self._save_checkpoint(checkpoint, recorder)
        await recorder.emit(
            EventType.APPROVAL_REQUIRED,
            {
                "waiver_id": waiver_id,
                "approval_id": approval_id,
                "fine_id": plan.fine_id,
                "requested_amount": recommendation.proposed_amount,
                "status": "PendingApproval",
                "reason_code": recommendation.reason_code,
                "risk_flags": recommendation.risk_flags,
                "citations": citation_json,
                "message": "Supervisor approval is required before execution. The fine balance has not changed.",
                "tools_used": tool_budget.history,
            },
        )

    async def _collect_policy_evidence(
        self,
        recorder: RunRecorder,
        queries: list[str],
        budget: ToolBudget,
        deadline: float,
    ) -> list[dict[str, Any]]:
        hits: list[dict[str, Any]] = []
        seen: set[str] = set()
        for query in queries:
            response = await self._call_tool(
                recorder,
                self._policy_tools,
                "policy_read",
                "search_policies",
                {"query": query, "top_k": 4, "effective_on": self._settings.as_of_date.isoformat()},
                budget,
                deadline,
            )
            results = response.get("results", []) if isinstance(response, dict) else []
            if not isinstance(results, list) or not results:
                continue
            documents = [str(item.get("text", "")) for item in results if isinstance(item, dict)]
            verdict, unavailable = await self._screen(
                f"Retrieved policy documents for query: {query[:100]}",
                stage="retrieved_policy",
                documents=documents,
            )
            if unavailable:
                await recorder.emit(
                    EventType.SAFETY_DEGRADED,
                    {
                        "stage": "retrieved_policy",
                        "provider": self._safety.provider,
                        "effect": "write workflow fails closed",
                    },
                )
                raise WorkflowFailure(
                    "Safety screening is unavailable, so the waiver workflow stopped without creating a draft or changing any balance."
                )
            if verdict is not None and not verdict.allowed:
                await recorder.emit(
                    EventType.SAFETY_SCREENED,
                    {
                        "stage": "retrieved_policy",
                        "allowed": False,
                        "provider": verdict.provider,
                        "categories": list(verdict.categories),
                    },
                )
                raise _SafetyBlocked(verdict, "retrieved_policy")
            await recorder.emit(
                EventType.SAFETY_SCREENED,
                {
                    "stage": "retrieved_policy",
                    "allowed": True,
                    "provider": verdict.provider if verdict is not None else self._safety.provider,
                    "categories": [],
                },
            )
            for hit in results:
                if not isinstance(hit, dict):
                    continue
                chunk_id = str(hit.get("chunkId", ""))
                if not chunk_id or chunk_id in seen:
                    continue
                seen.add(chunk_id)
                hits.append(hit)
                if len(hits) >= 24:
                    return hits
        return hits

    async def _screen_tool_content(self, payload: Any, *, stage: str, budget: ToolBudget) -> None:
        del budget
        content = json.dumps(payload, ensure_ascii=False, default=str)
        verdict, unavailable = await self._screen(
            f"Synthetic tool output returned to the assistant for stage {stage}.",
            stage=stage,
            documents=[content],
        )
        if unavailable:
            raise WorkflowFailure(
                "Safety screening is unavailable, so the waiver workflow stopped without creating a draft or changing any balance."
            )
        if verdict is not None and not verdict.allowed:
            raise _SafetyBlocked(verdict, stage)

    # ------------------------------------------------------------------ decision APIs
    async def approve(
        self,
        waiver_id: str,
        *,
        role: str,
        comment: str | None,
        correlation_id: str | None = None,
    ) -> ApprovalOutcome:
        actor = self._require_supervisor(role)
        checkpoint = await self._checkpoints.find_by_waiver(waiver_id)
        if checkpoint is None:
            raise WorkflowNotFoundError(f"Waiver {waiver_id} was not found in workflow checkpoints.")
        if checkpoint.status == "completed" and checkpoint.execution:
            prior = ExecutionView(**{**checkpoint.execution, "replayed": True})
            return ApprovalOutcome(
                run_id=checkpoint.run_id,
                waiver_id=waiver_id,
                status="completed",
                replayed=True,
                execution=prior,
                message="This waiver was already approved and executed. The recorded result is returned; no second execution occurred.",
                events=[],
            )
        if checkpoint.status in {"rejected", "no_action", "failed", "blocked"}:
            raise WaiverDecisionConflictError(
                f"Waiver {waiver_id} is {checkpoint.status} and cannot be approved. No balance changed.",
                code="invalid_state_transition",
            )
        if checkpoint.status not in {"awaiting_approval", "approved_pending_execution"} or not checkpoint.approval_id:
            raise WaiverDecisionConflictError(
                f"Waiver {waiver_id} is not awaiting approval.",
                code="invalid_state_transition",
            )

        recorder = RunRecorder(checkpoint.run_id, _noop_emit, start_sequence=_last_sequence(checkpoint.events))
        correlation = correlation_id or checkpoint.correlation_id
        await recorder.emit(
            EventType.APPROVAL_RECEIVED,
            {
                "waiver_id": waiver_id,
                "approval_id": checkpoint.approval_id,
                "decision": "approve",
                "actor": actor,
                "role": role,
                "demo_identity": True,
                "comment_provided": bool(comment and comment.strip()),
            },
        )

        if checkpoint.status == "awaiting_approval":
            try:
                approval = await self._ops_api.approve_waiver(
                    waiver_id, actor=actor, comment=comment, correlation_id=correlation
                )
            except OpsApiError as exc:
                safe = f"Approval could not be recorded: {_safe_text(exc.detail)}"
                await recorder.emit(
                    EventType.TOOL_FAILED, {"tool": "approve_waiver", "server": "ops-service-rest", "error": safe}
                )
                checkpoint.error = safe
                if exc.status_code == 409:
                    checkpoint.status = "failed"
                await self._save_checkpoint(checkpoint, recorder)
                raise WaiverDecisionConflictError(safe, code=exc.code) from exc
            if str(approval.get("status")) != "Approved":
                raise WaiverDecisionConflictError(
                    "The operations service did not confirm the approval. No balance changed.",
                    code="approval_not_confirmed",
                )
            if str(approval.get("approvalId")) != checkpoint.approval_id or str(approval.get("waiverId")) != waiver_id:
                raise WaiverDecisionConflictError(
                    "The approval record did not match the paused waiver. No balance changed.", code="approval_mismatch"
                )
            checkpoint.status = "approved_pending_execution"
            checkpoint.error = None
            await self._save_checkpoint(checkpoint, recorder)

        if not checkpoint.idempotency_key:
            raise WaiverDecisionConflictError(
                "The checkpoint is missing its idempotency key.", code="invalid_state_transition"
            )

        exec_budget = ToolBudget(4)
        exec_arguments: dict[str, Any] = {
            "waiver_id": waiver_id,
            "approval_id": checkpoint.approval_id,
            "idempotency_key": checkpoint.idempotency_key,
        }
        deadline = self._clock() + self._settings.max_workflow_seconds
        try:
            raw = await self._call_tool(
                recorder, self._ops_tools, "waiver_execute", "execute_waiver", exec_arguments, exec_budget, deadline
            )
        except ToolReportedError as exc:
            safe = f"Execution was rejected: {_safe_text(exc)} No balance was changed by this attempt."
            checkpoint.status = "failed"
            checkpoint.error = safe
            await self._save_checkpoint(checkpoint, recorder)
            await recorder.emit(EventType.RUN_FAILED, {"status": "failed", "error": safe, "message": safe})
            return ApprovalOutcome(
                run_id=checkpoint.run_id,
                waiver_id=waiver_id,
                status="failed",
                execution=None,
                message=safe,
                events=recorder.public_events(),
            )
        except ToolError:
            message = (
                "Waiver execution did not complete because the operations tool failed or timed out. "
                "The approval is recorded and a retry is safe because execution is idempotent."
            )
            await self._save_checkpoint(checkpoint, recorder)
            await recorder.emit(EventType.RUN_FAILED, {"status": "failed", "error": message, "message": message})
            return ApprovalOutcome(
                run_id=checkpoint.run_id,
                waiver_id=waiver_id,
                status="failed",
                execution=None,
                message=message,
                events=recorder.public_events(),
            )

        try:
            execution = self._execution_view(raw)
        except (KeyError, TypeError, ValueError) as exc:
            safe = "The operations service returned an unexpected execution result. No further action was taken."
            checkpoint.status = "failed"
            checkpoint.error = safe
            await self._save_checkpoint(checkpoint, recorder)
            await recorder.emit(EventType.RUN_FAILED, {"status": "failed", "error": safe, "message": safe})
            raise WaiverDecisionConflictError(safe, code="execution_result_invalid") from exc

        checkpoint.status = "completed"
        checkpoint.execution = execution.model_dump(mode="json")
        checkpoint.error = None
        await self._save_checkpoint(checkpoint, recorder)
        await recorder.emit(EventType.EXECUTION_COMPLETED, execution.model_dump(mode="json"))
        await recorder.emit(
            EventType.RUN_COMPLETED,
            {
                "status": "executed",
                "message": (
                    f"Waiver {waiver_id} executed. Remaining outstanding balance is "
                    f"{execution.remaining_outstanding:.2f} CAD and the fine status is {execution.fine_status}."
                ),
                "execution": execution.model_dump(mode="json"),
                "replayed": execution.replayed,
            },
        )
        return ApprovalOutcome(
            run_id=checkpoint.run_id,
            waiver_id=waiver_id,
            status="completed",
            replayed=execution.replayed,
            execution=execution,
            message=f"Waiver {waiver_id} executed and audited.",
            events=recorder.public_events(),
        )

    async def reject(
        self,
        waiver_id: str,
        *,
        role: str,
        comment: str,
        correlation_id: str | None = None,
    ) -> ApprovalOutcome:
        actor = self._require_supervisor(role)
        cleaned_comment = comment.strip()
        if not cleaned_comment:
            raise InvalidDecisionError("A rejection comment is required.")
        checkpoint = await self._checkpoints.find_by_waiver(waiver_id)
        if checkpoint is None:
            raise WorkflowNotFoundError(f"Waiver {waiver_id} was not found in workflow checkpoints.")
        if checkpoint.status == "rejected":
            return ApprovalOutcome(
                run_id=checkpoint.run_id,
                waiver_id=waiver_id,
                status="rejected",
                replayed=True,
                message="This waiver was already rejected. No execution occurred.",
                events=[],
            )
        if checkpoint.status != "awaiting_approval" or not checkpoint.approval_id:
            raise WaiverDecisionConflictError(
                f"Waiver {waiver_id} is {checkpoint.status} and cannot be rejected.",
                code="invalid_state_transition",
            )

        recorder = RunRecorder(checkpoint.run_id, _noop_emit, start_sequence=_last_sequence(checkpoint.events))
        correlation = correlation_id or checkpoint.correlation_id
        await recorder.emit(
            EventType.APPROVAL_RECEIVED,
            {
                "waiver_id": waiver_id,
                "approval_id": checkpoint.approval_id,
                "decision": "reject",
                "actor": actor,
                "role": role,
                "demo_identity": True,
                "comment_provided": True,
            },
        )
        try:
            approval = await self._ops_api.reject_waiver(
                waiver_id, actor=actor, comment=cleaned_comment, correlation_id=correlation
            )
        except OpsApiError as exc:
            safe = f"Rejection could not be recorded: {_safe_text(exc.detail)}"
            await recorder.emit(
                EventType.TOOL_FAILED, {"tool": "reject_waiver", "server": "ops-service-rest", "error": safe}
            )
            checkpoint.error = safe
            if exc.status_code == 409:
                checkpoint.status = "failed"
            await self._save_checkpoint(checkpoint, recorder)
            raise WaiverDecisionConflictError(safe, code=exc.code) from exc
        if str(approval.get("status")) != "Rejected":
            raise WaiverDecisionConflictError(
                "The operations service did not confirm the rejection. No balance changed.",
                code="rejection_not_confirmed",
            )
        checkpoint.status = "rejected"
        checkpoint.error = None
        await self._save_checkpoint(checkpoint, recorder)
        await recorder.emit(
            EventType.RUN_COMPLETED,
            {
                "status": "rejected",
                "decision": "reject",
                "message": "Waiver request was rejected. No balance changed and no execution occurred.",
                "executed": False,
            },
        )
        return ApprovalOutcome(
            run_id=checkpoint.run_id,
            waiver_id=waiver_id,
            status="rejected",
            replayed=False,
            execution=None,
            message="Waiver request rejected; nothing was executed.",
            events=recorder.public_events(),
        )

    # ------------------------------------------------------------------ queries
    async def get_run(self, run_id: str) -> RunView | None:
        checkpoint = await self._checkpoints.get(run_id)
        return self._run_view(checkpoint)

    async def get_waiver_run(self, waiver_id: str) -> RunView | None:
        checkpoint = await self._checkpoints.find_by_waiver(waiver_id)
        return self._run_view(checkpoint)

    def _run_view(self, checkpoint: Checkpoint | None) -> RunView | None:
        if checkpoint is None:
            return None
        return RunView(
            run_id=checkpoint.run_id,
            status=checkpoint.status,
            route=checkpoint.route,
            message=checkpoint.message,
            fine_id=checkpoint.fine_id,
            waiver_id=checkpoint.waiver_id,
            approval_id=checkpoint.approval_id,
            recommendation=checkpoint.recommendation,
            citations=checkpoint.citations,
            execution=checkpoint.execution,
            error=checkpoint.error,
            answer=checkpoint.answer,
            answer_source=checkpoint.answer_source,
            events=checkpoint.events[-40:],
            created_at=checkpoint.created_at,
            updated_at=checkpoint.updated_at,
        )

    async def list_pending_approvals(self) -> list[dict[str, Any]]:
        return await self._ops_api.list_pending_approvals()

    # ------------------------------------------------------------------ helpers
    def _normalize_role(self, role: str) -> str:
        cleaned = role.strip().lower()
        if cleaned not in DEMO_ROLE_ACTORS:
            raise RoleNotAllowedError("Unknown demo role. Use 'staff' or 'supervisor'.")
        return cleaned

    def _require_supervisor(self, role: str) -> str:
        if role.strip().lower() != "supervisor":
            raise RoleNotAllowedError("Supervisor demo role is required for approval decisions.")
        return DEMO_ROLE_ACTORS["supervisor"]

    def _ensure_deadline(self, deadline: float) -> None:
        if self._clock() > deadline:
            raise WorkflowTimeoutError("The run exceeded its time limit. No further action was taken.")

    @staticmethod
    def _ensure_mapping(value: Any, keys: tuple[str, ...]) -> None:
        if not isinstance(value, dict) or any(key not in value or value[key] is None for key in keys):
            raise WorkflowFailure(
                "A library tool returned an unexpected response shape. No draft was created and no balance changed."
            )

    async def _screen(
        self,
        text: str,
        *,
        stage: str,
        documents: list[str] | None = None,
    ) -> tuple[SafetyVerdict | None, bool]:
        del stage
        try:
            verdict = await self._safety.screen(text, documents=documents)
            return verdict, False
        except SafetyUnavailableError:
            return None, True
        except Exception:
            LOGGER.warning("Safety client raised an unexpected error; treating safety as unavailable")
            return None, True

    async def _call_tool(
        self,
        recorder: RunRecorder,
        client: ToolInvoker,
        stage: str,
        tool: str,
        arguments: dict[str, Any],
        budget: ToolBudget,
        deadline: float,
    ) -> Any:
        self._ensure_deadline(deadline)
        started = time.perf_counter()
        try:
            result = await client.call_tool(stage, tool, arguments, budget)
        except ToolError as exc:
            await recorder.emit(
                EventType.TOOL_FAILED,
                {
                    "tool": tool,
                    "server": client.server_name,
                    "stage": stage,
                    "error": self._safe_tool_error(exc),
                    "kind": type(exc).__name__,
                    "latency_ms": round((time.perf_counter() - started) * 1000.0, 2),
                    "arguments": self._summarize_arguments(tool, arguments),
                },
            )
            raise
        await recorder.emit(
            EventType.TOOL_CALLED,
            {
                "tool": tool,
                "server": client.server_name,
                "stage": stage,
                "ok": True,
                "latency_ms": round((time.perf_counter() - started) * 1000.0, 2),
                "arguments": self._summarize_arguments(tool, arguments),
            },
        )
        return result

    @staticmethod
    def _safe_tool_error(exc: ToolError) -> str:
        if isinstance(exc, ToolReportedError):
            return _safe_text(exc, 300)
        if isinstance(exc, ToolTimeoutError):
            return "Tool call timed out or could not reach the MCP server."
        return "Tool call was not permitted or failed."

    @staticmethod
    def _summarize_arguments(tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
        if tool == "search_policies":
            return {
                "query": _safe_text(arguments.get("query", ""), 160),
                "top_k": arguments.get("top_k"),
                "effective_on": arguments.get("effective_on"),
                "doc_types": arguments.get("doc_types"),
            }
        if tool == "create_waiver_draft":
            citations = arguments.get("citations", [])
            return {
                "fine_id": arguments.get("fine_id"),
                "requested_amount": arguments.get("requested_amount"),
                "reason_code": arguments.get("reason_code"),
                "citation_count": len(citations) if isinstance(citations, list) else 0,
                "evidence_chars": len(str(arguments.get("evidence_json", ""))),
            }
        if tool == "execute_waiver":
            return {"waiver_id": arguments.get("waiver_id"), "approval_id": arguments.get("approval_id")}
        return {
            key: value
            for key, value in arguments.items()
            if key in {"fine_id", "loan_id", "member_id", "date", "doc_id", "section"}
        }

    def _validate_recommendation_semantics(
        self,
        recommendation: WaiverRecommendation,
        evidence: dict[str, Any],
        available_hits: dict[str, dict[str, Any]],
    ) -> list[str]:
        errors: list[str] = []
        outstanding = float(evidence["fine"]["outstandingAmount"])
        _, citation_errors = self._citation_views(recommendation.citations, available_hits)
        errors.extend(citation_errors)
        if recommendation.eligible:
            if recommendation.proposed_amount > outstanding + 1e-9:
                errors.append(
                    f"proposed_amount {recommendation.proposed_amount:.2f} exceeds the outstanding balance {outstanding:.2f}"
                )
            if outstanding > 100.0 or recommendation.proposed_amount > 100.0:
                errors.append(
                    "waivers above 100.00 must be escalated to the Library Manager, not recommended for drafting"
                )
        return errors

    def _citation_views(
        self,
        citations: list[CitationRef],
        available_hits: dict[str, dict[str, Any]],
    ) -> tuple[list[CitationView], list[str]]:
        views: list[CitationView] = []
        errors: list[str] = []
        for ref in citations:
            key = ref.reference
            hit = available_hits.get(key)
            if hit is None or hit.get("status") != "current":
                errors.append(f"Citation {key} is not present in the retrieved current policy evidence.")
                continue
            if str(hit.get("effectiveDate")) != ref.effective_date.isoformat():
                errors.append(f"Citation {key} effective_date does not match retrieved policy metadata.")
                continue
            section = self._corpus_validator.get(ref.document_id, ref.section)
            if section is None:
                errors.append(
                    f"Citation {key} is not a current indexed section effective on {self._settings.as_of_date.isoformat()}."
                )
                continue
            views.append(
                CitationView(
                    document_id=section.document_id,
                    section=section.section,
                    title=section.title,
                    section_title=section.section_title,
                    effective_date=section.effective_date,
                    citation_reference=section.chunk_id,
                )
            )
        return views, errors

    @staticmethod
    def _execution_view(raw: Any) -> ExecutionView:
        if not isinstance(raw, dict):
            raise TypeError("execution result was not an object")
        return ExecutionView(
            execution_id=str(raw["executionId"]),
            waiver_id=str(raw["waiverId"]),
            approval_id=str(raw["approvalId"]),
            waiver_status=str(raw["waiverStatus"]),
            amount_waived=float(raw["amountWaived"]),
            remaining_outstanding=float(raw["remainingOutstanding"]),
            fine_status=str(raw["fineStatus"]),
            replayed=bool(raw["replayed"]),
            executed_by=str(raw["executedBy"]),
            executed_at=str(raw["executedAt"]),
        )

    async def _save_checkpoint(self, checkpoint: Checkpoint, recorder: RunRecorder | None = None) -> None:
        if recorder is not None:
            existing = {int(item.get("sequence", 0)) for item in checkpoint.events if isinstance(item, dict)}
            for event in recorder.public_events():
                sequence = int(event.get("sequence", 0))
                if sequence not in existing:
                    checkpoint.events.append(event)
                    existing.add(sequence)
            checkpoint.events = checkpoint.events[-80:]
        checkpoint.updated_at = _now_iso()
        checkpoint.updated_at_epoch = time.time()
        await self._checkpoints.save(checkpoint)

    async def _fail_chat(self, checkpoint: Checkpoint, recorder: RunRecorder, message: str) -> None:
        checkpoint.status = "failed"
        checkpoint.error = message
        await self._save_checkpoint(checkpoint, recorder)
        await recorder.emit(EventType.RUN_FAILED, {"status": "failed", "error": message, "message": message})

    async def _block_chat(
        self, checkpoint: Checkpoint, recorder: RunRecorder, stage: str, verdict: SafetyVerdict
    ) -> None:
        await recorder.emit(
            EventType.SAFETY_BLOCKED,
            {
                "stage": stage,
                "provider": verdict.provider,
                "categories": list(verdict.categories),
                "reason": verdict.reason,
            },
        )
        checkpoint.status = "blocked"
        checkpoint.error = f"Blocked by prompt-injection safety screening at {stage}."
        await self._save_checkpoint(checkpoint, recorder)
        tools_used = [
            str(item["data"]["tool"])
            for item in checkpoint.events
            if isinstance(item, dict)
            and item.get("event") == EventType.TOOL_CALLED
            and isinstance(item.get("data"), dict)
            and "tool" in item["data"]
        ]
        await recorder.emit(
            EventType.RUN_COMPLETED,
            {
                "status": "blocked",
                "safety_blocked": True,
                "message": (
                    "This request was blocked by prompt-injection safety screening. "
                    "No draft or write action was taken and no balance changed."
                ),
                "tools_used": tools_used,
            },
        )

    async def _complete_chat(
        self,
        checkpoint: Checkpoint,
        recorder: RunRecorder,
        *,
        status: str,
        data: dict[str, Any],
        save_status: str | None = None,
    ) -> None:
        checkpoint.status = save_status if save_status is not None else "completed"  # type: ignore[assignment]
        checkpoint.error = None
        if isinstance(data.get("answer"), str):
            checkpoint.answer = data["answer"]
        if isinstance(data.get("answer_source"), str):
            checkpoint.answer_source = data["answer_source"]
        if isinstance(data.get("citations"), list):
            checkpoint.citations = data["citations"]
        await self._save_checkpoint(checkpoint, recorder)
        await recorder.emit(EventType.RUN_COMPLETED, {"status": status, **data})
