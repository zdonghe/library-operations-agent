"""Policy search service: validation, provider selection, and minimal telemetry."""

from __future__ import annotations

import json
import logging
import os
import re
import time
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, Literal, Protocol

from opentelemetry import trace

from library_ops_common.azure_search import AzureSearchSettings
from library_ops_common.corpus import PolicySection, load_corpus
from library_ops_common.embeddings import AzureOpenAIEmbedder, Embedder, HashingEmbedder
from library_ops_common.local_index import LocalPolicyIndex, RetrievedSection
from policy_mcp.models import PolicySearchHit, PolicySearchResponse, PolicySectionResponse

LOGGER = logging.getLogger("policy_mcp.service")
TRACER = trace.get_tracer("library_policy_mcp")

MAX_TOP_K = 8
MAX_QUERY_LENGTH = 500
ALLOWED_DOC_TYPES = frozenset({"policy", "procedure", "faq", "guidance"})
_DOC_ID_PATTERN = re.compile(r"^[A-Z0-9][A-Z0-9_-]{1,63}$")
_SECTION_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.-]{0,31}$")


class PolicyValidationError(ValueError):
    """Invalid tool arguments supplied by a caller or model."""


class PolicyLookupError(LookupError):
    """Requested policy section does not exist in the indexed corpus."""


@dataclass(frozen=True, slots=True)
class PolicyServiceConfig:
    mode: Literal["offline", "live"]
    corpus_dir: Path
    as_of_date: date
    embedder: Embedder | None = None
    azure_settings: AzureSearchSettings | None = None


class SearchBackend(Protocol):
    @property
    def adapter_name(self) -> str: ...

    async def search(
        self,
        query: str,
        *,
        top_k: int,
        mode: Literal["keyword", "vector", "hybrid"],
        status: str | None,
        effective_on: date | None,
        doc_types: Sequence[str] | None,
    ) -> list[RetrievedSection]: ...


def _find_repo_corpus_dir() -> Path:
    env_value = os.environ.get("POLICY_CORPUS_DIR")
    if env_value:
        return Path(env_value).expanduser().resolve()
    candidates = [Path.cwd().resolve(), Path(__file__).resolve()]
    for start in candidates:
        current = start if start.is_dir() else start.parent
        for directory in (current, *current.parents):
            candidate = directory / "data" / "policies"
            if candidate.is_dir():
                return candidate
    return Path("data/policies")


def config_from_env() -> PolicyServiceConfig:
    """Build service configuration from environment variables (offline by default)."""

    raw_mode = os.environ.get("LIBRARY_OPS_MODE", "offline").strip().lower()
    if raw_mode not in {"offline", "live"}:
        raise RuntimeError(f"LIBRARY_OPS_MODE must be 'offline' or 'live', got {raw_mode!r}.")
    mode: Literal["offline", "live"] = "live" if raw_mode == "live" else "offline"
    corpus_dir = _find_repo_corpus_dir()
    as_of_raw = os.environ.get("POLICY_AS_OF_DATE", "").strip()
    as_of = date.fromisoformat(as_of_raw) if as_of_raw else date.today()

    if mode == "offline":
        return PolicyServiceConfig(mode=mode, corpus_dir=corpus_dir, as_of_date=as_of)

    # Live mode: Azure AI Search hybrid + semantic retrieval with Foundry/Azure OpenAI embeddings.
    # Unverified until Azure access is authenticated; see docs/preflight.md.
    search_settings = AzureSearchSettings.from_env()
    embedding_endpoint = os.environ.get("AZURE_OPENAI_ENDPOINT", "").strip()
    if not embedding_endpoint:
        raise RuntimeError("AZURE_OPENAI_ENDPOINT is required for live embedding calls.")
    embedder = AzureOpenAIEmbedder(
        endpoint=embedding_endpoint,
        deployment=search_settings.embedder_deployment,
    )
    return PolicyServiceConfig(
        mode=mode,
        corpus_dir=corpus_dir,
        as_of_date=as_of,
        embedder=embedder,
        azure_settings=search_settings,
    )


class _LocalBackend:
    def __init__(self, index: LocalPolicyIndex) -> None:
        self._index = index

    @property
    def adapter_name(self) -> str:
        return f"local-offline-emulator:{self._index.embedder_name}"

    async def search(
        self,
        query: str,
        *,
        top_k: int,
        mode: Literal["keyword", "vector", "hybrid"],
        status: str | None,
        effective_on: date | None,
        doc_types: Sequence[str] | None,
    ) -> list[RetrievedSection]:
        return await self._index.search(
            query,
            top_k=top_k,
            mode=mode,
            status=status,
            effective_on=effective_on,
            doc_types=doc_types,
        )


class _AzureBackend:
    """Adapter wrapper around the lazily imported Azure AI Search client."""

    def __init__(self, settings: AzureSearchSettings, embedder: Embedder) -> None:
        self._settings = settings
        self._embedder = embedder
        self._client: Any = None

    @property
    def adapter_name(self) -> str:
        suffix = "semantic-hybrid" if self._settings.use_semantic else "hybrid"
        return f"azure-ai-search:{self._settings.index_name}:{suffix}"

    async def search(
        self,
        query: str,
        *,
        top_k: int,
        mode: Literal["keyword", "vector", "hybrid"],
        status: str | None,
        effective_on: date | None,
        doc_types: Sequence[str] | None,
    ) -> list[RetrievedSection]:
        from library_ops_common.azure_search import AzurePolicyIndex

        if self._client is None:
            self._client = AzurePolicyIndex(self._settings, self._embedder)
        return await self._client.search(
            query,
            top_k=top_k,
            mode=mode,
            status=status,
            effective_on=effective_on,
            doc_types=doc_types,
        )


class PolicyService:
    """Validated, privacy-conscious access to the synthetic policy corpus."""

    def __init__(self, config: PolicyServiceConfig, *, backend: SearchBackend | None = None) -> None:
        self._config = config
        self._sections: list[PolicySection] = load_corpus(config.corpus_dir)
        self._sections_by_chunk = {section.chunk_id: section for section in self._sections}
        if backend is not None:
            self._backend = backend
        elif config.mode == "offline":
            embedder = config.embedder or HashingEmbedder()
            self._backend = _LocalBackend(LocalPolicyIndex(self._sections, embedder=embedder))
        elif config.azure_settings is not None and config.embedder is not None:
            self._backend = _AzureBackend(config.azure_settings, config.embedder)
        else:
            raise RuntimeError("Live policy search requires Azure settings and an embedding provider.")

    @property
    def mode(self) -> str:
        return self._config.mode

    @property
    def adapter_name(self) -> str:
        return self._backend.adapter_name

    @property
    def section_count(self) -> int:
        return len(self._sections)

    @property
    def as_of_date(self) -> date:
        return self._config.as_of_date

    def _validate_query(self, query: str) -> str:
        if not isinstance(query, str):
            raise PolicyValidationError("query must be a string.")
        cleaned = query.strip()
        if not cleaned:
            raise PolicyValidationError("query must not be empty.")
        if len(cleaned) > MAX_QUERY_LENGTH:
            raise PolicyValidationError(f"query must be at most {MAX_QUERY_LENGTH} characters.")
        return cleaned

    @staticmethod
    def _validate_top_k(top_k: int) -> int:
        if isinstance(top_k, bool) or not isinstance(top_k, int):
            raise PolicyValidationError("top_k must be an integer.")
        if top_k < 1 or top_k > MAX_TOP_K:
            raise PolicyValidationError(f"top_k must be between 1 and {MAX_TOP_K}.")
        return top_k

    def _validate_effective_on(self, effective_on: str | None) -> date:
        if effective_on is None or effective_on == "":
            return self._config.as_of_date
        if not isinstance(effective_on, str):
            raise PolicyValidationError("effective_on must be an ISO date string (YYYY-MM-DD).")
        try:
            parsed = date.fromisoformat(effective_on.strip())
        except ValueError as exc:
            raise PolicyValidationError("effective_on must be an ISO date string (YYYY-MM-DD).") from exc
        return parsed

    @staticmethod
    def _validate_doc_types(doc_types: Sequence[str] | None) -> list[str] | None:
        if doc_types is None:
            return None
        if isinstance(doc_types, str):
            raise PolicyValidationError("doc_types must be a list of document types.")
        normalized: list[str] = []
        for item in doc_types:
            if not isinstance(item, str):
                raise PolicyValidationError("doc_types entries must be strings.")
            value = item.strip().lower()
            if value not in ALLOWED_DOC_TYPES:
                raise PolicyValidationError(
                    f"Unsupported doc_types value '{item}'. Allowed values: {', '.join(sorted(ALLOWED_DOC_TYPES))}."
                )
            if value not in normalized:
                normalized.append(value)
        if not normalized:
            raise PolicyValidationError("doc_types must contain at least one document type when provided.")
        return normalized

    async def search_policies(
        self,
        query: str,
        top_k: int = 5,
        effective_on: str | None = None,
        doc_types: list[str] | None = None,
    ) -> PolicySearchResponse:
        """Search current policy sections effective on a date and return cited hits."""

        cleaned_query = self._validate_query(query)
        validated_top_k = self._validate_top_k(top_k)
        parsed_effective = self._validate_effective_on(effective_on)
        validated_types = self._validate_doc_types(doc_types)

        started = time.perf_counter()
        with TRACER.start_as_current_span("policy_mcp.search_policies") as span:
            span.set_attribute("policy.mode", self._config.mode)
            span.set_attribute("policy.top_k", validated_top_k)
            span.set_attribute("policy.query_length", len(cleaned_query))
            span.set_attribute("policy.doc_type_filter_count", len(validated_types or []))
            hits = await self._backend.search(
                cleaned_query,
                top_k=validated_top_k,
                mode="hybrid",
                status="current",
                effective_on=parsed_effective,
                doc_types=validated_types,
            )
            elapsed_ms = (time.perf_counter() - started) * 1000.0
            span.set_attribute("policy.result_count", len(hits))
            span.set_attribute("policy.latency_ms", round(elapsed_ms, 3))

        LOGGER.info(
            json.dumps(
                {
                    "event": "policy.search.completed",
                    "mode": self._config.mode,
                    "adapter": self.adapter_name,
                    "topK": validated_top_k,
                    "queryLength": len(cleaned_query),
                    "effectiveOn": parsed_effective.isoformat(),
                    "resultCount": len(hits),
                    "latencyMs": round(elapsed_ms, 3),
                }
            )
        )
        return PolicySearchResponse(
            query=cleaned_query,
            mode="hybrid",
            adapter=self.adapter_name,
            effective_on=parsed_effective,
            top_k=validated_top_k,
            result_count=len(hits),
            results=[
                PolicySearchHit(
                    rank=hit.rank,
                    chunk_id=hit.section.chunk_id,
                    document_id=hit.section.document_id,
                    title=hit.section.title,
                    section=hit.section.section,
                    section_title=hit.section.section_title,
                    effective_date=hit.section.effective_date,
                    status=hit.section.status,
                    authority=hit.section.authority,
                    source_type=hit.section.source_type,
                    citation_reference=hit.section.citation_reference,
                    score=round(hit.score, 6),
                    keyword_score=None if hit.keyword_score is None else round(hit.keyword_score, 6),
                    vector_score=None if hit.vector_score is None else round(hit.vector_score, 6),
                    text=hit.section.text,
                )
                for hit in hits
            ],
        )

    async def get_policy_section(self, doc_id: str, section: str) -> PolicySectionResponse:
        """Return the exact text and metadata for one indexed section."""

        if not isinstance(doc_id, str) or not _DOC_ID_PATTERN.match(doc_id.strip()):
            raise PolicyValidationError("doc_id must be an uppercase document identifier such as FIN-WAIVER-2026.")
        if not isinstance(section, str) or not _SECTION_PATTERN.match(section.strip()):
            raise PolicyValidationError("section must be a section identifier such as 4.2.")
        chunk_id = f"{doc_id.strip()}#{section.strip()}"
        found = self._sections_by_chunk.get(chunk_id)
        if found is None:
            raise PolicyLookupError(f"Policy section {chunk_id} was not found in the indexed corpus.")
        return PolicySectionResponse(
            mode=self._config.mode,
            adapter=self.adapter_name,
            chunk_id=found.chunk_id,
            document_id=found.document_id,
            title=found.title,
            section=found.section,
            section_title=found.section_title,
            effective_date=found.effective_date,
            status=found.status,
            authority=found.authority,
            source_type=found.source_type,
            citation_reference=found.citation_reference,
            text=found.text,
        )
