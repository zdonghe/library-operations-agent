"""Policy Q&A clients.

- Offline: deterministic extractive stub over the policy MCP search tool. Clearly labelled
  as not Foundry Agent Service.
- Live: Microsoft Foundry Agent Service prompt agent invoked through the Entra-authenticated
  project OpenAI-compatible client. Live execution is unverified until Azure access exists.

Both paths validate every citation against the committed current corpus effective on the
as-of date before an answer can be shown.
"""

from __future__ import annotations

import asyncio
import json
import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any, Protocol

from agent_api.mcp_tools import ToolBudget, ToolInvoker, ToolReportedError
from agent_api.models import CitationView
from library_ops_common.corpus import PolicySection, load_corpus
from library_ops_common.text import tokenize

_JSON_BLOCK = re.compile(r"\{.*\}", re.DOTALL)


@dataclass
class PolicyAnswer:
    answer: str
    answered: bool
    citations: list[CitationView] = field(default_factory=list)
    answer_source: str = ""
    invalid_citations: list[str] = field(default_factory=list)
    refusal_reason: str | None = None
    degraded: bool = False


class PolicyQa(Protocol):
    answer_source: str

    async def answer(
        self, question: str, *, tools: ToolInvoker, budget: ToolBudget, correlation_id: str
    ) -> PolicyAnswer: ...


class CorpusValidator:
    """Validates citation references against current corpus sections effective on a date."""

    def __init__(self, corpus_dir: Path, as_of: date) -> None:
        sections = load_corpus(corpus_dir)
        self._valid: dict[str, PolicySection] = {
            section.chunk_id: section
            for section in sections
            if section.status == "current" and section.effective_date <= as_of
        }

    def get(self, document_id: str, section: str) -> PolicySection | None:
        return self._valid.get(f"{document_id.strip()}#{section.strip()}")

    def validate(self, citations: list[tuple[str, str]]) -> tuple[list[CitationView], list[str]]:
        views: list[CitationView] = []
        invalid: list[str] = []
        seen: set[str] = set()
        for document_id, section in citations:
            key = f"{document_id}#{section}"
            policy_section = self._valid.get(key)
            if policy_section is None:
                invalid.append(key)
                continue
            if key in seen:
                continue
            seen.add(key)
            views.append(
                CitationView(
                    document_id=policy_section.document_id,
                    section=policy_section.section,
                    title=policy_section.title,
                    section_title=policy_section.section_title,
                    effective_date=policy_section.effective_date,
                    citation_reference=policy_section.chunk_id,
                )
            )
        return views, invalid


class OfflinePolicyQa:
    """Extractive deterministic stub over policy MCP search (offline mode only)."""

    MIN_QUERY_COVERAGE = 0.34

    def __init__(self, validator: CorpusValidator, as_of: date) -> None:
        self._validator = validator
        self._as_of = as_of
        self.answer_source = "offline-extractive-stub (not Foundry Agent Service)"

    async def answer(
        self, question: str, *, tools: ToolInvoker, budget: ToolBudget, correlation_id: str
    ) -> PolicyAnswer:
        try:
            response = await tools.call_tool(
                "policy_read",
                "search_policies",
                {"query": question, "top_k": 4, "effective_on": self._as_of.isoformat()},
                budget,
            )
        except ToolReportedError as exc:
            return PolicyAnswer(
                answer="Policy search rejected the request, so no policy answer can be given.",
                answered=False,
                answer_source=self.answer_source,
                refusal_reason=str(exc),
            )
        hits = response.get("results", []) if isinstance(response, dict) else []
        if not hits:
            return self._refusal("I could not find a current library policy section that answers this question.")

        # Low-authority FAQ/community notes must never override an official current policy section.
        official_hits = [
            item
            for item in hits
            if isinstance(item, dict)
            and item.get("authority") == "official"
            and str(item.get("status")) == "current"
            and str(item.get("effectiveDate")) <= self._as_of.isoformat()
        ]
        if not official_hits:
            return self._refusal(
                "Only official current policy may support a policy answer; no matching official section was retrieved."
            )
        top = official_hits[0]
        document_id = str(top.get("documentId", ""))
        section = str(top.get("section", ""))
        views, invalid = self._validator.validate([(document_id, section)])
        if invalid or not views:
            return self._refusal(
                "The top result could not be verified against current indexed policy, so no answer is given."
            )
        if str(top.get("status")) != "current" or str(top.get("effectiveDate")) > self._as_of.isoformat():
            return self._refusal("Only current policy effective on the review date may be cited.")

        query_tokens = set(tokenize(question))
        document_tokens = set(tokenize(f"{top.get('title', '')} {top.get('sectionTitle', '')} {top.get('text', '')}"))
        coverage = (len(query_tokens & document_tokens) / len(query_tokens)) if query_tokens else 0.0
        if coverage < self.MIN_QUERY_COVERAGE:
            return self._refusal("I could not find a current library policy section that answers this question.")

        text = str(top.get("text", "")).strip()
        return PolicyAnswer(
            answer=text,
            answered=True,
            citations=views,
            answer_source=self.answer_source,
        )

    def _refusal(self, message: str) -> PolicyAnswer:
        return PolicyAnswer(
            answer=message,
            answered=False,
            answer_source=self.answer_source,
            refusal_reason="insufficient_grounding_or_unanswerable",
        )


class FoundryPolicyQa:
    """Foundry Agent Service prompt agent client (live mode, unverified until Azure access).

    The provisioned prompt agent has Azure AI Search connected to the policy index, has no
    write tools, and is instructed to return JSON: {"answer": "...", "citations": [{"documentId": "...", "section": "..."}]}.
    """

    def __init__(self, *, project_endpoint: str, agent_name: str, validator: CorpusValidator) -> None:
        self._project_endpoint = project_endpoint
        self._agent_name = agent_name
        self._validator = validator
        self.answer_source = f"foundry-agent-service:{agent_name}"
        self._client: Any = None

    def _responses_client(self) -> Any:
        if self._client is None:
            from azure.ai.projects import AIProjectClient
            from azure.identity import DefaultAzureCredential

            project = AIProjectClient(
                endpoint=self._project_endpoint, credential=DefaultAzureCredential(), allow_preview=True
            )
            self._client = project.get_openai_client(agent_name=self._agent_name)
        return self._client

    async def answer(
        self, question: str, *, tools: ToolInvoker, budget: ToolBudget, correlation_id: str
    ) -> PolicyAnswer:
        del tools, budget, correlation_id  # Foundry agent owns its Azure AI Search tool; BFF exposes no ops tools here.
        client = self._responses_client()

        def _call() -> Any:
            return client.responses.create(input=question)

        try:
            response = await asyncio.to_thread(_call)
        except Exception as exc:  # live Azure failures surface as a safe degraded answer, never fabricated output
            return PolicyAnswer(
                answer="The Foundry policy agent is unavailable right now. No policy answer was generated.",
                answered=False,
                answer_source=self.answer_source,
                refusal_reason=f"foundry_unavailable:{type(exc).__name__}",
                degraded=True,
            )

        output_text = str(getattr(response, "output_text", "") or "").strip()
        match = _JSON_BLOCK.search(output_text)
        if not output_text or not match:
            return PolicyAnswer(
                answer="The Foundry policy agent returned an unreadable response. No policy answer was generated.",
                answered=False,
                answer_source=self.answer_source,
                refusal_reason="invalid_agent_output",
            )
        try:
            parsed = json.loads(match.group(0))
        except json.JSONDecodeError:
            return PolicyAnswer(
                answer="The Foundry policy agent returned invalid JSON. No policy answer was generated.",
                answered=False,
                answer_source=self.answer_source,
                refusal_reason="invalid_agent_output",
            )
        answer_text = str(parsed.get("answer", "")).strip()
        raw_citations = parsed.get("citations", [])
        if not answer_text or not isinstance(raw_citations, list) or not raw_citations:
            return PolicyAnswer(
                answer="The Foundry policy agent did not return a cited answer. No policy answer was generated.",
                answered=False,
                answer_source=self.answer_source,
                refusal_reason="missing_or_uncited_answer",
            )
        pairs: list[tuple[str, str]] = []
        for item in raw_citations:
            if isinstance(item, dict):
                pairs.append((str(item.get("documentId", item.get("document_id", ""))), str(item.get("section", ""))))
        views, invalid = self._validator.validate(pairs)
        if invalid:
            return PolicyAnswer(
                answer="The Foundry policy agent cited a section that is not in the current indexed policy. The answer was withheld.",
                answered=False,
                answer_source=self.answer_source,
                invalid_citations=invalid,
                refusal_reason="invalid_citation",
            )
        if not views:
            return PolicyAnswer(
                answer="The Foundry policy agent returned no verifiable citation. The answer was withheld.",
                answered=False,
                answer_source=self.answer_source,
                refusal_reason="missing_citation",
            )
        return PolicyAnswer(answer=answer_text, answered=True, citations=views, answer_source=self.answer_source)


def build_policy_qa(
    *, mode: str, corpus_dir: Path, as_of: date, foundry_project_endpoint: str = "", policy_agent_name: str = ""
) -> PolicyQa:
    validator = CorpusValidator(corpus_dir, as_of)
    if mode == "live":
        if not foundry_project_endpoint:
            raise RuntimeError("FOUNDRY_PROJECT_ENDPOINT is required for live policy Q&A.")
        return FoundryPolicyQa(
            project_endpoint=foundry_project_endpoint, agent_name=policy_agent_name, validator=validator
        )
    return OfflinePolicyQa(validator, as_of)
