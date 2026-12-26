"""Run the offline retrieval baselines (keyword, vector emulator, hybrid RRF) and write evidence.

Usage (from the repository root):
    uv run python scripts/eval/retrieval_eval.py \
        --queries data/eval/retrieval_queries.jsonl \
        --json docs/evidence/m2-retrieval-eval.json \
        --markdown docs/evidence/m2-retrieval-eval.md \
        --as-of 2026-12-25
"""

from __future__ import annotations

import argparse
import asyncio
import json
from collections.abc import Sequence
from datetime import UTC, date, datetime
from pathlib import Path

from library_ops_common.corpus import corpus_stats, load_corpus
from library_ops_common.embeddings import HashingEmbedder
from library_ops_common.local_index import LocalPolicyIndex
from library_ops_common.metrics import evaluate_retrieval, load_retrieval_queries, render_markdown


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


async def _run(args: argparse.Namespace) -> dict[str, object]:
    root = _repo_root()
    corpus_dir = Path(args.corpus_dir) if args.corpus_dir else root / "data" / "policies"
    queries_path = Path(args.queries) if args.queries else root / "data" / "eval" / "retrieval_queries.jsonl"
    sections = load_corpus(corpus_dir)
    embedder = HashingEmbedder(dimensions=args.dimensions)
    index = LocalPolicyIndex(sections, embedder=embedder)
    queries = load_retrieval_queries(queries_path)
    report = await evaluate_retrieval(
        index,
        queries,
        modes=("keyword", "vector", "hybrid"),
        top_k=args.top_k,
        as_of=date.fromisoformat(args.as_of),
        corpus_stats_override=corpus_stats(sections),
        mode_label="offline-local-emulator (NOT Azure AI Search, NOT a semantic embedding model)",
    )
    report["queriesFile"] = str(queries_path.resolve().relative_to(root)).replace("\\", "/")
    report["generatedAtUtc"] = datetime.now(UTC).isoformat()
    report["limitations"] = [
        "Offline local adapter: Okapi BM25 keyword search, deterministic feature-hashing vector "
        "emulator, and RRF hybrid fusion.",
        "No Azure AI Search, no semantic ranker, no neural embeddings were used in this run.",
        "Unanswerable abstention for keyword search means zero positive BM25 matches; vector/hybrid "
        "may return low-similarity guesses, which is reported rather than hidden.",
        "Latency is local in-process retrieval only and is not an Azure latency claim.",
        "Recall is measured per expected section; multi-section queries require all listed sections "
        "to reach recall 1.0.",
    ]
    return report


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--queries", default=None)
    parser.add_argument("--corpus-dir", default=None)
    parser.add_argument("--json", default="docs/evidence/m2-retrieval-eval.json")
    parser.add_argument("--markdown", default="docs/evidence/m2-retrieval-eval.md")
    parser.add_argument("--as-of", default="2026-12-25")
    parser.add_argument("--top-k", type=int, default=5)
    parser.add_argument("--dimensions", type=int, default=384)
    args = parser.parse_args(argv)

    report = asyncio.run(_run(args))
    json_path = Path(args.json)
    markdown_path = Path(args.markdown)
    json_path.parent.mkdir(parents=True, exist_ok=True)
    markdown_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.write_text(json.dumps(report, indent=2, sort_keys=False) + "\n", encoding="utf-8")
    markdown_path.write_text(render_markdown(report), encoding="utf-8")

    for mode, payload in report["modes"].items():  # type: ignore[union-attr]
        summary = payload["summary"]
        print(
            f"{mode:8s} recall@1={summary['recall@1']} recall@3={summary['recall@3']} "
            f"recall@5={summary['recall@5']} mrr={summary['mrr']} precision@3={summary['precision@3']} "
            f"nonCurrentLeaks={summary['nonCurrentLeaks']} "
            f"unanswerableAbstained={summary['unanswerableAbstained']}/{summary['unanswerableCount']} "
            f"p95ms={summary['latencyMsP95']}"
        )
    print(f"Wrote {json_path} and {markdown_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
