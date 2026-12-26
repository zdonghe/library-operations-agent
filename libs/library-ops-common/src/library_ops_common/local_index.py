"""Local deterministic retrieval adapter (keyword, vector emulator, hybrid RRF).

This adapter runs entirely offline over the committed policy corpus. It exists so
CI and local development can exercise retrieval logic without Azure. It is not
Azure AI Search and must be labelled as the local emulator in any evidence.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from typing import Literal

from library_ops_common.corpus import PolicySection
from library_ops_common.embeddings import Embedder, HashingEmbedder, cosine_similarity
from library_ops_common.text import BM25Index

RetrievalMode = Literal["keyword", "vector", "hybrid"]

_AUTHORITY_RANK = {"official": 0, "guidance": 1, "community": 2}


@dataclass(frozen=True, slots=True)
class RetrievedSection:
    """One ranked retrieval hit with its originating policy section."""

    section: PolicySection
    score: float
    rank: int
    mode: str
    keyword_score: float | None = None
    vector_score: float | None = None

    def to_evidence_dict(self) -> dict[str, object]:
        item = self.section
        return {
            "rank": self.rank,
            "chunkId": item.chunk_id,
            "documentId": item.document_id,
            "title": item.title,
            "section": item.section,
            "sectionTitle": item.section_title,
            "effectiveDate": item.effective_date.isoformat(),
            "status": item.status,
            "authority": item.authority,
            "sourceType": item.source_type,
            "citationReference": item.citation_reference,
            "score": round(self.score, 6),
            "keywordScore": None if self.keyword_score is None else round(self.keyword_score, 6),
            "vectorScore": None if self.vector_score is None else round(self.vector_score, 6),
            "mode": self.mode,
            "text": item.text,
        }


class LocalPolicyIndex:
    """In-memory retrieval over the synthetic corpus for deterministic offline use."""

    RRF_CONSTANT = 60.0
    VECTOR_MIN_SIMILARITY = 0.05

    def __init__(self, sections: Sequence[PolicySection], *, embedder: Embedder | None = None) -> None:
        self._sections = list(sections)
        self._embedder: Embedder = embedder or HashingEmbedder()
        self._bm25 = BM25Index([f"{item.title} {item.section_title} {item.text}" for item in self._sections])
        self._vectors: list[list[float]] = []
        self._vectors_ready = False

    @property
    def sections(self) -> list[PolicySection]:
        return list(self._sections)

    @property
    def embedder_name(self) -> str:
        return self._embedder.name

    async def _ensure_vectors(self) -> None:
        if not self._vectors_ready:
            texts = [f"{item.title} {item.section_title} {item.text}" for item in self._sections]
            self._vectors = await self._embedder.embed_texts(texts)
            self._vectors_ready = True

    def _candidate_indices(
        self,
        *,
        status: str | None,
        effective_on: date | None,
        doc_types: Sequence[str] | None,
    ) -> list[int]:
        allowed_types = {value.lower() for value in doc_types} if doc_types else None
        candidates: list[int] = []
        for index, item in enumerate(self._sections):
            if item.is_adversarial or item.status == "adversarial":
                continue
            if status is not None and item.status != status:
                continue
            if effective_on is not None and item.effective_date > effective_on:
                continue
            if allowed_types is not None and item.source_type not in allowed_types:
                continue
            candidates.append(index)
        return candidates

    def _keyword_ranking(self, query: str, candidates: Sequence[int]) -> dict[int, float]:
        if not candidates:
            return {}
        scores = self._bm25.score_all(query)
        ranking: dict[int, float] = {}
        for index in candidates:
            score = scores[index]
            if score > 0.0:
                ranking[index] = score
        return ranking

    async def _vector_ranking(self, query: str, candidates: Sequence[int]) -> dict[int, float]:
        await self._ensure_vectors()
        if not candidates:
            return {}
        query_vector = (await self._embedder.embed_texts([query]))[0]
        ranking: dict[int, float] = {}
        for index in candidates:
            similarity = cosine_similarity(query_vector, self._vectors[index])
            if similarity >= self.VECTOR_MIN_SIMILARITY:
                ranking[index] = similarity
        return ranking

    def _tie_break_key(self, index: int) -> tuple[int, str]:
        item = self._sections[index]
        return (_AUTHORITY_RANK.get(item.authority, 9), item.chunk_id)

    async def search(
        self,
        query: str,
        *,
        top_k: int = 5,
        mode: RetrievalMode = "hybrid",
        status: str | None = "current",
        effective_on: date | None = None,
        doc_types: Sequence[str] | None = None,
    ) -> list[RetrievedSection]:
        """Search the local index and return up to ``top_k`` ranked sections.

        Hybrid ranking fuses keyword and vector rankings with reciprocal rank
        fusion (k = 60). Only positive keyword matches and vectors above the
        minimum similarity threshold are eligible.
        """

        candidates = self._candidate_indices(status=status, effective_on=effective_on, doc_types=doc_types)
        if mode == "keyword":
            keyword_ranking = self._keyword_ranking(query, candidates)
            ordered = sorted(keyword_ranking.items(), key=lambda pair: (-pair[1], self._tie_break_key(pair[0])))
            return [
                RetrievedSection(
                    section=self._sections[index],
                    score=score,
                    rank=rank,
                    mode=mode,
                    keyword_score=score,
                )
                for rank, (index, score) in enumerate(ordered[:top_k], start=1)
            ]

        vector_ranking = await self._vector_ranking(query, candidates)
        if mode == "vector":
            ordered_vector = sorted(vector_ranking.items(), key=lambda pair: (-pair[1], self._tie_break_key(pair[0])))
            return [
                RetrievedSection(
                    section=self._sections[index],
                    score=score,
                    rank=rank,
                    mode=mode,
                    vector_score=score,
                )
                for rank, (index, score) in enumerate(ordered_vector[:top_k], start=1)
            ]

        if mode != "hybrid":
            raise ValueError(f"Unsupported retrieval mode: {mode}")

        keyword_ranking = self._keyword_ranking(query, candidates)
        fused: dict[int, float] = {}
        keyword_sorted = sorted(keyword_ranking.items(), key=lambda pair: (-pair[1], self._tie_break_key(pair[0])))
        vector_sorted = sorted(vector_ranking.items(), key=lambda pair: (-pair[1], self._tie_break_key(pair[0])))
        for position, (index, _score) in enumerate(keyword_sorted, start=1):
            fused[index] = fused.get(index, 0.0) + 1.0 / (self.RRF_CONSTANT + position)
        for position, (index, _score) in enumerate(vector_sorted, start=1):
            fused[index] = fused.get(index, 0.0) + 1.0 / (self.RRF_CONSTANT + position)

        ordered_fused = sorted(fused.items(), key=lambda pair: (-pair[1], self._tie_break_key(pair[0])))
        return [
            RetrievedSection(
                section=self._sections[index],
                score=score,
                rank=rank,
                mode=mode,
                keyword_score=keyword_ranking.get(index),
                vector_score=vector_ranking.get(index),
            )
            for rank, (index, score) in enumerate(ordered_fused[:top_k], start=1)
        ]
