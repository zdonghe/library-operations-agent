"""Retrieval evaluation: Recall@k, MRR, precision, superseded leaks, abstention, latency."""

from __future__ import annotations

import json
import math
import statistics
import time
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

from library_ops_common.corpus import CorpusStats, corpus_stats
from library_ops_common.local_index import LocalPolicyIndex, RetrievalMode, RetrievedSection

DEFAULT_K_VALUES = (1, 3, 5)


@dataclass(frozen=True, slots=True)
class RetrievalQuery:
    id: str
    category: str
    query: str
    expected_sections: tuple[str, ...]
    answerable: bool
    effective_on: date | None = None
    doc_types: tuple[str, ...] | None = None
    notes: str = ""


def load_retrieval_queries(path: Path) -> list[RetrievalQuery]:
    queries: list[RetrievalQuery] = []
    seen: set[str] = set()
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        raw: Any = json.loads(line)
        query_id = str(raw["id"])
        if query_id in seen:
            raise ValueError(f"{path}:{line_number}: duplicate query id {query_id}")
        seen.add(query_id)
        expected = tuple(str(item) for item in raw.get("expected_sections", []))
        answerable = bool(raw.get("answerable", bool(expected)))
        if answerable and not expected:
            raise ValueError(f"{path}:{line_number}: answerable queries need expected_sections")
        effective_raw = raw.get("effective_on")
        doc_types_raw = raw.get("doc_types")
        queries.append(
            RetrievalQuery(
                id=query_id,
                category=str(raw.get("category", "general")),
                query=str(raw["query"]),
                expected_sections=expected,
                answerable=answerable,
                effective_on=date.fromisoformat(effective_raw) if effective_raw else None,
                doc_types=tuple(str(item) for item in doc_types_raw) if doc_types_raw else None,
                notes=str(raw.get("notes", "")),
            )
        )
    if not queries:
        raise ValueError(f"No retrieval queries found in {path}")
    return queries


def _percentile(values: Sequence[float], fraction: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = max(0, min(len(ordered) - 1, math.ceil(fraction * len(ordered)) - 1))
    return ordered[index]


async def evaluate_retrieval(
    index: LocalPolicyIndex,
    queries: Sequence[RetrievalQuery],
    *,
    modes: Sequence[RetrievalMode] = ("keyword", "vector", "hybrid"),
    top_k: int = 5,
    k_values: Sequence[int] = DEFAULT_K_VALUES,
    as_of: date,
    corpus_stats_override: CorpusStats | None = None,
    mode_label: str = "offline-local-emulator",
) -> dict[str, Any]:
    """Run each query through every mode and return raw metrics and per-query details."""

    effective_k_values = tuple(sorted(set(k_values) | {top_k}))
    max_k = max(effective_k_values)
    per_mode: dict[str, Any] = {}
    corpus = corpus_stats_override or corpus_stats(index.sections)

    for mode in modes:
        per_query: list[dict[str, Any]] = []
        latencies_ms: list[float] = []
        for item in queries:
            effective_on = item.effective_on or as_of
            started = time.perf_counter()
            results: list[RetrievedSection] = await index.search(
                item.query,
                top_k=max_k,
                mode=mode,
                status="current",
                effective_on=effective_on,
                doc_types=item.doc_types,
            )
            latency_ms = (time.perf_counter() - started) * 1000.0
            latencies_ms.append(latency_ms)
            retrieved_ids = [hit.section.chunk_id for hit in results]
            expected = list(item.expected_sections)
            relevant_ranks = [rank for rank, chunk_id in enumerate(retrieved_ids, start=1) if chunk_id in expected]

            recall_at: dict[str, float | None] = {}
            for k in effective_k_values:
                if not item.answerable:
                    recall_at[f"recall@{k}"] = None
                    continue
                hits = sum(1 for chunk_id in retrieved_ids[:k] if chunk_id in expected)
                recall_at[f"recall@{k}"] = hits / len(expected)

            reciprocal_rank = (
                (1.0 / relevant_ranks[0])
                if (item.answerable and relevant_ranks)
                else (0.0 if item.answerable else None)
            )
            top3 = retrieved_ids[:3]
            precision_at_3 = (
                (sum(1 for chunk_id in top3 if chunk_id in expected) / len(top3))
                if (item.answerable and top3)
                else (0.0 if item.answerable else None)
            )
            superseded_or_noncurrent = [hit.section.chunk_id for hit in results if hit.section.status != "current"]
            per_query.append(
                {
                    "id": item.id,
                    "category": item.category,
                    "query": item.query,
                    "answerable": item.answerable,
                    "expectedSections": expected,
                    "retrievedTopK": retrieved_ids[:top_k],
                    "relevantRanks": relevant_ranks,
                    "recallAtK": recall_at,
                    "reciprocalRank": reciprocal_rank,
                    "precisionAt3": precision_at_3,
                    "returnedCount": len(results),
                    "abstained": len(results) == 0,
                    "nonCurrentReturned": superseded_or_noncurrent,
                    "latencyMs": round(latency_ms, 3),
                    "hits": [hit.to_evidence_dict() for hit in results[:top_k]],
                }
            )

        answerable = [row for row in per_query if row["answerable"]]
        unanswerable = [row for row in per_query if not row["answerable"]]
        summary: dict[str, Any] = {
            "queryCount": len(per_query),
            "answerableCount": len(answerable),
            "unanswerableCount": len(unanswerable),
            "failedQueryIds": [
                row["id"] for row in answerable if not any(rank <= top_k for rank in row["relevantRanks"])
            ],
        }
        for k in effective_k_values:
            values = [row["recallAtK"][f"recall@{k}"] for row in answerable]
            summary[f"recall@{k}"] = round(statistics.fmean(values), 4) if values else None
            summary[f"recall@{k}_hits"] = sum(
                1
                for row in answerable
                if any(chunk_id in row["expectedSections"] for chunk_id in row["retrievedTopK"][:k])
            )
        summary["mrr"] = (
            round(statistics.fmean([row["reciprocalRank"] for row in answerable]), 4) if answerable else None
        )
        summary["precision@3"] = (
            round(statistics.fmean([row["precisionAt3"] for row in answerable]), 4) if answerable else None
        )
        summary["nonCurrentLeaks"] = sum(len(row["nonCurrentReturned"]) for row in per_query)
        summary["unanswerableAbstained"] = sum(1 for row in unanswerable if row["abstained"])
        summary["unanswerableAbstentionRate"] = (
            round(sum(1 for row in unanswerable if row["abstained"]) / len(unanswerable), 4) if unanswerable else None
        )
        summary["latencyMsMean"] = round(statistics.fmean(latencies_ms), 3) if latencies_ms else 0.0
        summary["latencyMsP50"] = round(_percentile(latencies_ms, 0.50), 3)
        summary["latencyMsP95"] = round(_percentile(latencies_ms, 0.95), 3)
        per_mode[mode] = {"summary": summary, "queries": per_query}

    return {
        "schemaVersion": 1,
        "mode": mode_label,
        "corpus": corpus.to_dict(),
        "index": {
            "embedder": index.embedder_name,
            "topK": top_k,
            "kValues": list(effective_k_values),
            "asOf": as_of.isoformat(),
        },
        "queriesFile": None,
        "modes": per_mode,
    }


def render_markdown(report: dict[str, Any]) -> str:
    """Render the headline metrics as a compact Markdown table for docs."""

    corpus_current = report["corpus"]["currentSections"]
    corpus_documents = report["corpus"]["currentDocuments"]
    corpus_superseded = report["corpus"]["supersededSections"]
    index = report["index"]
    lines = [
        f"# Retrieval evaluation ({report['mode']})",
        "",
        f"- Corpus: {corpus_current} current sections across {corpus_documents} current documents "
        f"({corpus_superseded} superseded sections present but filtered).",
        f"- Index/adapter: `{index['embedder']}`, top_k={index['topK']}, as_of={index['asOf']}.",
        f"- Queries file: `{report.get('queriesFile')}`.",
        "",
        "| Mode | Queries | Recall@1 | Recall@3 | Recall@5 | MRR | Precision@3 | Non-current leaks "
        "| Unanswerable abstention | p50 ms | p95 ms |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    row_template = (
        "| {mode} | {n} ({a} answerable, {u} unanswerable) | {r1} | {r3} | {r5} | {mrr} | {p3} | {leaks} "
        "| {abs_rate} ({abs_hits}/{u}) | {p50} | {p95} |"
    )
    for mode, payload in report["modes"].items():
        summary = payload["summary"]
        lines.append(
            row_template.format(
                mode=mode,
                n=summary["queryCount"],
                a=summary["answerableCount"],
                u=summary["unanswerableCount"],
                r1=summary.get("recall@1"),
                r3=summary.get("recall@3"),
                r5=summary.get("recall@5"),
                mrr=summary["mrr"],
                p3=summary["precision@3"],
                leaks=summary["nonCurrentLeaks"],
                abs_rate=summary["unanswerableAbstentionRate"],
                abs_hits=summary["unanswerableAbstained"],
                p50=summary["latencyMsP50"],
                p95=summary["latencyMsP95"],
            )
        )
    lines.append("")
    for mode, payload in report["modes"].items():
        failed = payload["summary"]["failedQueryIds"]
        if failed:
            lines.append(f"- {mode} failed queries (no expected section in top_k): {', '.join(failed)}")
    lines.append("")
    lines.append(
        "The offline vector mode uses a deterministic feature-hashing emulator, not a semantic embedding "
        "model or Azure AI Search. Latency is local in-process retrieval time only and is not an Azure "
        "latency claim."
    )
    return "\n".join(lines) + "\n"
