"""Synthetic policy corpus loading and validation.

All policy content in this repository is fictional and exists only to exercise
retrieval, agent guardrails, and evaluation. Adversarial fixtures are stored in
a separate directory and excluded from the default index.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

VALID_STATUSES = frozenset({"current", "superseded", "adversarial"})
VALID_AUTHORITIES = frozenset({"official", "guidance", "community"})
VALID_SOURCE_TYPES = frozenset({"policy", "procedure", "faq", "guidance"})
REQUIRED_DOCUMENT_FIELDS = (
    "documentId",
    "title",
    "effectiveDate",
    "status",
    "authority",
    "sourceType",
    "sections",
)
REQUIRED_SECTION_FIELDS = ("section", "title", "text")


class CorpusError(ValueError):
    """Raised when a synthetic policy document fails validation."""


@dataclass(frozen=True, slots=True)
class PolicySection:
    """One addressable, citable policy section (index chunk)."""

    chunk_id: str
    document_id: str
    title: str
    section: str
    section_title: str
    effective_date: date
    status: str
    authority: str
    source_type: str
    text: str
    citation_reference: str
    document_path: str
    is_adversarial: bool = False


@dataclass(frozen=True, slots=True)
class CorpusStats:
    documents: int
    sections: int
    current_sections: int
    superseded_sections: int
    adversarial_sections: int
    current_documents: int

    def to_dict(self) -> dict[str, int]:
        return {
            "documents": self.documents,
            "sections": self.sections,
            "currentSections": self.current_sections,
            "supersededSections": self.superseded_sections,
            "adversarialSections": self.adversarial_sections,
            "currentDocuments": self.current_documents,
        }


def _fail(path: Path, message: str) -> CorpusError:
    return CorpusError(f"{path}: {message}")


def load_corpus(corpus_dir: Path, *, include_adversarial: bool = False) -> list[PolicySection]:
    """Load and validate every policy JSON document under ``corpus_dir``.

    Files in an ``adversarial`` subdirectory, or documents whose status is
    ``adversarial``, are skipped unless ``include_adversarial`` is true.
    """

    root = Path(corpus_dir)
    if not root.is_dir():
        raise CorpusError(f"Policy corpus directory does not exist: {root}")

    sections: list[PolicySection] = []
    seen_chunks: set[str] = set()
    seen_documents: set[str] = set()

    for path in sorted(root.rglob("*.json")):
        relative = path.relative_to(root).as_posix()
        in_adversarial_dir = "adversarial" in path.relative_to(root).parts
        try:
            raw: Any = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise _fail(path, f"invalid JSON: {exc}") from exc
        if not isinstance(raw, dict):
            raise _fail(path, "document root must be a JSON object")
        for field in REQUIRED_DOCUMENT_FIELDS:
            if field not in raw:
                raise _fail(path, f"missing document field '{field}'")

        document_id = raw["documentId"]
        if not isinstance(document_id, str) or not document_id or not document_id.strip():
            raise _fail(path, "documentId must be a non-empty string")
        status = raw["status"]
        if status not in VALID_STATUSES:
            raise _fail(path, f"status must be one of {sorted(VALID_STATUSES)}")
        authority = raw["authority"]
        if authority not in VALID_AUTHORITIES:
            raise _fail(path, f"authority must be one of {sorted(VALID_AUTHORITIES)}")
        source_type = raw["sourceType"]
        if source_type not in VALID_SOURCE_TYPES:
            raise _fail(path, f"sourceType must be one of {sorted(VALID_SOURCE_TYPES)}")
        if document_id in seen_documents:
            raise _fail(path, f"duplicate documentId '{document_id}'")
        seen_documents.add(document_id)

        try:
            effective_date = date.fromisoformat(raw["effectiveDate"])
        except (TypeError, ValueError) as exc:
            raise _fail(path, f"effectiveDate must be ISO yyyy-mm-dd: {exc}") from exc

        is_adversarial_doc = status == "adversarial" or in_adversarial_dir
        if is_adversarial_doc and not include_adversarial:
            continue

        title = raw["title"]
        raw_sections = raw["sections"]
        if not isinstance(title, str) or not title.strip():
            raise _fail(path, "title must be a non-empty string")
        if not isinstance(raw_sections, list) or not raw_sections:
            raise _fail(path, "sections must be a non-empty list")

        for raw_section in raw_sections:
            if not isinstance(raw_section, dict):
                raise _fail(path, "each section must be a JSON object")
            for field in REQUIRED_SECTION_FIELDS:
                if field not in raw_section:
                    raise _fail(path, f"missing section field '{field}'")
            section_id = raw_section["section"]
            section_title = raw_section["title"]
            text = raw_section["text"]
            if not all(isinstance(value, str) and value.strip() for value in (section_id, section_title, text)):
                raise _fail(path, "section, title, and text must be non-empty strings")
            chunk_id = f"{document_id}#{section_id}"
            if chunk_id in seen_chunks:
                raise _fail(path, f"duplicate chunk id '{chunk_id}'")
            seen_chunks.add(chunk_id)
            sections.append(
                PolicySection(
                    chunk_id=chunk_id,
                    document_id=document_id,
                    title=title.strip(),
                    section=section_id.strip(),
                    section_title=section_title.strip(),
                    effective_date=effective_date,
                    status=status,
                    authority=authority,
                    source_type=source_type,
                    text=text.strip(),
                    citation_reference=chunk_id,
                    document_path=relative,
                    is_adversarial=is_adversarial_doc,
                )
            )

    if not sections:
        raise CorpusError(f"No policy sections found under {root}")
    return sections


def corpus_stats(sections: list[PolicySection]) -> CorpusStats:
    """Summarize counts by status for evidence and docs."""

    current = [section for section in sections if section.status == "current"]
    superseded = [section for section in sections if section.status == "superseded"]
    adversarial = [section for section in sections if section.status == "adversarial" or section.is_adversarial]
    documents = {section.document_id for section in sections}
    current_documents = {section.document_id for section in current}
    return CorpusStats(
        documents=len(documents),
        sections=len(sections),
        current_sections=len(current),
        superseded_sections=len(superseded),
        adversarial_sections=len(adversarial),
        current_documents=len(current_documents),
    )
