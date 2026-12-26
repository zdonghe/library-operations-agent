"""Azure AI Search adapter (live mode).

This module is written against the official ``azure-search-documents`` SDK and is
imported lazily so offline tests never need Azure credentials. Live execution is
blocked until an Azure subscription is authenticated (see docs/preflight.md); the
adapter is therefore marked unverified in evidence until a live run succeeds.

No API keys are accepted. Authentication uses Microsoft Entra ID tokens through
``azure.identity`` (DefaultAzureCredential or ManagedIdentityCredential).
"""

from __future__ import annotations

import os
import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from typing import Any, Literal

from library_ops_common.corpus import PolicySection
from library_ops_common.embeddings import Embedder
from library_ops_common.local_index import RetrievedSection

VECTOR_PROFILE = "library-policy-hnsw"
SEMANTIC_CONFIG = "library-policy-semantic"
_KEY_SANITIZER = re.compile(r"[^A-Za-z0-9_-]")


def azure_document_key(chunk_id: str) -> str:
    """Azure AI Search keys allow only letters, digits, underscore, dash, equals."""

    return _KEY_SANITIZER.sub("_", chunk_id)


@dataclass(frozen=True, slots=True)
class AzureSearchSettings:
    endpoint: str
    index_name: str
    embedder_deployment: str
    use_semantic: bool = True
    semantic_configuration_name: str = SEMANTIC_CONFIG
    vector_field: str = "vector"
    api_version: str | None = None

    @classmethod
    def from_env(cls) -> AzureSearchSettings:
        endpoint = os.environ.get("AZURE_AI_SEARCH_ENDPOINT", "").strip()
        index_name = os.environ.get("AZURE_AI_SEARCH_INDEX", "library-policy-sections").strip()
        deployment = os.environ.get(
            "FOUNDRY_EMBEDDING_DEPLOYMENT", os.environ.get("FOUNDRY_EMBEDDING_MODEL", "")
        ).strip()
        if not endpoint:
            raise RuntimeError("AZURE_AI_SEARCH_ENDPOINT is required for live Azure AI Search mode.")
        if not deployment:
            raise RuntimeError(
                "FOUNDRY_EMBEDDING_DEPLOYMENT (or FOUNDRY_EMBEDDING_MODEL) is required for live embedding calls."
            )
        return cls(
            endpoint=endpoint,
            index_name=index_name,
            embedder_deployment=deployment,
            use_semantic=os.environ.get("AZURE_SEARCH_USE_SEMANTIC", "true").lower() in {"1", "true", "yes"},
        )


def _credential() -> Any:
    from azure.identity import DefaultAzureCredential

    return DefaultAzureCredential()


def build_index_definition(index_name: str, dimensions: int) -> Any:
    """Create the Azure AI Search index schema for section-level hybrid retrieval."""

    from azure.search.documents.indexes.models import (
        HnswAlgorithmConfiguration,
        SearchField,
        SearchFieldDataType,
        SearchIndex,
        SemanticConfiguration,
        SemanticField,
        SemanticPrioritizedFields,
        SemanticSearch,
        SimpleField,
        VectorSearch,
        VectorSearchProfile,
    )

    string = SearchFieldDataType.String
    fields = [
        SimpleField(name="chunk_id", type=string, key=True, filterable=True),
        SimpleField(name="document_id", type=string, filterable=True, facetable=True),
        SearchField(name="title", type=string, searchable=True, filterable=True),
        SimpleField(name="section", type=string, filterable=True),
        SearchField(name="section_title", type=string, searchable=True),
        SimpleField(name="effective_date", type=SearchFieldDataType.DateTimeOffset, filterable=True, sortable=True),
        SimpleField(name="status", type=string, filterable=True, facetable=True),
        SimpleField(name="authority", type=string, filterable=True, facetable=True),
        SimpleField(name="source_type", type=string, filterable=True, facetable=True),
        SearchField(name="text", type=string, searchable=True),
        SearchField(name="citation_reference", type=string, searchable=True, filterable=True),
        SearchField(
            name="vector",
            type=SearchFieldDataType.Collection(SearchFieldDataType.Single),
            searchable=True,
            vector_search_dimensions=dimensions,
            vector_search_profile_name=VECTOR_PROFILE,
        ),
    ]
    vector_search = VectorSearch(
        profiles=[VectorSearchProfile(name=VECTOR_PROFILE, algorithm_configuration_name="library-policy-hnsw")],
        algorithms=[HnswAlgorithmConfiguration(name="library-policy-hnsw")],
    )
    semantic_search = SemanticSearch(
        default_configuration_name=SEMANTIC_CONFIG,
        configurations=[
            SemanticConfiguration(
                name=SEMANTIC_CONFIG,
                prioritized_fields=SemanticPrioritizedFields(
                    title_field=SemanticField(field_name="title"),
                    content_fields=[SemanticField(field_name="text"), SemanticField(field_name="section_title")],
                ),
            )
        ],
    )
    return SearchIndex(name=index_name, fields=fields, vector_search=vector_search, semantic_search=semantic_search)


class AzurePolicyIndex:
    """Live Azure AI Search hybrid retriever (default mode)."""

    def __init__(self, settings: AzureSearchSettings, embedder: Embedder) -> None:
        self._settings = settings
        self._embedder = embedder
        self._client: Any = None

    @property
    def embedder_name(self) -> str:
        return self._embedder.name

    def _search_client(self) -> Any:
        if self._client is None:
            from azure.search.documents import SearchClient

            kwargs: dict[str, Any] = {
                "endpoint": self._settings.endpoint,
                "index_name": self._settings.index_name,
                "credential": _credential(),
            }
            if self._settings.api_version:
                kwargs["api_version"] = self._settings.api_version
            self._client = SearchClient(**kwargs)
        return self._client

    @staticmethod
    def _odata_date(value: date) -> str:
        return datetime.combine(value, time.min, tzinfo=UTC).strftime("%Y-%m-%dT%H:%M:%SZ")

    def _filter(
        self,
        *,
        status: str | None,
        effective_on: date | None,
        doc_types: Sequence[str] | None,
    ) -> str | None:
        clauses: list[str] = []
        if status:
            safe_status = status.replace("'", "''")
            clauses.append(f"status eq '{safe_status}'")
        if effective_on is not None:
            clauses.append(f"effective_date le {self._odata_date(effective_on)}")
        if doc_types:
            joined = ",".join(f"'{value.replace(chr(39), chr(39) * 2)}'" for value in doc_types)
            clauses.append(f"search.in(source_type, '{joined}', ',')")
        return " and ".join(clauses) if clauses else None

    async def search(
        self,
        query: str,
        *,
        top_k: int = 5,
        mode: Literal["keyword", "vector", "hybrid"] = "hybrid",
        status: str | None = "current",
        effective_on: date | None = None,
        doc_types: Sequence[str] | None = None,
    ) -> list[RetrievedSection]:
        """Run keyword, vector, or hybrid search (hybrid adds semantic ranking when enabled)."""

        from azure.search.documents.models import VectorizedQuery

        client = self._search_client()
        filter_expression = self._filter(status=status, effective_on=effective_on, doc_types=doc_types)
        select = [
            "chunk_id",
            "document_id",
            "title",
            "section",
            "section_title",
            "effective_date",
            "status",
            "authority",
            "source_type",
            "text",
            "citation_reference",
        ]

        kwargs: dict[str, Any] = {
            "search_text": query if mode in {"keyword", "hybrid"} else None,
            "top": top_k,
            "select": select,
            "filter": filter_expression,
            "include_total_count": False,
        }
        if mode in {"vector", "hybrid"}:
            query_vector = (await self._embedder.embed_texts([query]))[0]
            kwargs["vector_queries"] = [
                VectorizedQuery(
                    vector=query_vector,
                    k_nearest_neighbors=max(top_k * 2, 5),
                    fields=self._settings.vector_field,
                )
            ]
        if mode == "hybrid" and self._settings.use_semantic:
            kwargs["query_type"] = "semantic"
            kwargs["semantic_configuration_name"] = self._settings.semantic_configuration_name
        elif mode == "hybrid":
            # Without semantic ranker the SDK still performs hybrid BM25 + vector fusion.
            kwargs["query_type"] = "simple"

        results: list[RetrievedSection] = []
        for rank, item in enumerate(client.search(**kwargs), start=1):
            section = _section_from_document(item)
            semantic_score = item.get("@search.reranker_score") if hasattr(item, "get") else None
            base_score = item.get("@search.score", 0.0) if hasattr(item, "get") else 0.0
            score = float(semantic_score if semantic_score is not None else base_score)
            keyword_score = float(base_score) if mode in {"keyword", "hybrid"} else None
            vector_score = float(base_score) if mode == "vector" else None
            results.append(
                RetrievedSection(
                    section=section,
                    score=score,
                    rank=rank,
                    mode="azure-hybrid-semantic"
                    if mode == "hybrid" and self._settings.use_semantic
                    else f"azure-{mode}",
                    keyword_score=keyword_score,
                    vector_score=vector_score,
                )
            )
        return results


def _section_from_document(document: Any) -> PolicySection:
    effective_raw = document["effective_date"]
    if isinstance(effective_raw, datetime):
        effective = effective_raw.date()
    elif isinstance(effective_raw, date):
        effective = effective_raw
    else:
        effective = date.fromisoformat(str(effective_raw)[:10])
    chunk_id = document.get("citation_reference") or document["chunk_id"]
    return PolicySection(
        chunk_id=chunk_id,
        document_id=document["document_id"],
        title=document["title"],
        section=document["section"],
        section_title=document["section_title"],
        effective_date=effective,
        status=document["status"],
        authority=document["authority"],
        source_type=document["source_type"],
        text=document["text"],
        citation_reference=chunk_id,
        document_path="azure-ai-search",
    )


async def index_policies_live(
    sections: Sequence[PolicySection],
    embedder: Embedder,
    settings: AzureSearchSettings,
    *,
    batch_size: int = 16,
) -> dict[str, Any]:
    """Create or update the index and upload embedded section documents idempotently."""

    from azure.search.documents import SearchClient
    from azure.search.documents.indexes import SearchIndexClient

    credential = _credential()
    index_client = SearchIndexClient(endpoint=settings.endpoint, credential=credential)
    index_definition = build_index_definition(settings.index_name, embedder.dimensions)
    index_client.create_or_update_index(index_definition)

    search_client = SearchClient(endpoint=settings.endpoint, index_name=settings.index_name, credential=credential)
    uploaded = 0
    for start in range(0, len(sections), batch_size):
        batch = list(sections[start : start + batch_size])
        texts = [f"{item.title} {item.section_title} {item.text}" for item in batch]
        vectors = await embedder.embed_texts(texts)
        documents = [
            {
                "chunk_id": azure_document_key(item.chunk_id),
                "document_id": item.document_id,
                "title": item.title,
                "section": item.section,
                "section_title": item.section_title,
                "effective_date": datetime.combine(item.effective_date, time.min, tzinfo=UTC),
                "status": item.status,
                "authority": item.authority,
                "source_type": item.source_type,
                "text": item.text,
                "citation_reference": item.citation_reference,
                "vector": vector,
            }
            for item, vector in zip(batch, vectors, strict=True)
        ]
        results = search_client.upload_documents(documents=documents)
        failed = [result for result in results if not result.succeeded]
        if failed:
            raise RuntimeError(f"Azure AI Search rejected {len(failed)} documents: {failed[0].error_message}")
        uploaded += len(documents)

    return {
        "index": settings.index_name,
        "documentsIndexed": uploaded,
        "vectorDimensions": embedder.dimensions,
        "embedder": embedder.name,
        "useSemantic": settings.use_semantic,
    }
