"""Pydantic contracts returned by the policy MCP tools (camelCase JSON for the BFF/UI)."""

from __future__ import annotations

from datetime import date

from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel


class _ApiModel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, serialize_by_alias=True)


class PolicySearchHit(_ApiModel):
    rank: int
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
    score: float
    keyword_score: float | None = None
    vector_score: float | None = None
    text: str


class PolicySearchResponse(_ApiModel):
    query: str
    mode: str
    adapter: str
    effective_on: date
    top_k: int
    result_count: int
    results: list[PolicySearchHit]


class PolicySectionResponse(_ApiModel):
    mode: str
    adapter: str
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
    text: str
