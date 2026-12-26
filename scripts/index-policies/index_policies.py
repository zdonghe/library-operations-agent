"""Index the synthetic policy corpus into Azure AI Search, or report corpus stats offline.

Usage (from the repository root):
    # Offline/dry run: no Azure calls. Writes corpus statistics evidence.
    uv run python scripts/index-policies/index_policies.py --mode offline \
        --json docs/evidence/m2-policy-corpus.json

    # Live: requires Azure login / managed identity and live endpoints in the environment.
    uv run python scripts/index-policies/index_policies.py --mode live \
        --json docs/evidence/m2-azure-index.json
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from library_ops_common.azure_search import (
    AzureSearchSettings,
    azure_document_key,
    build_index_definition,
    index_policies_live,
)
from library_ops_common.corpus import corpus_stats, load_corpus
from library_ops_common.embeddings import AzureOpenAIEmbedder


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def _corpus_digest(sections: Sequence[Any]) -> str:
    digest = hashlib.sha256()
    for section in sorted(sections, key=lambda item: item.chunk_id):
        digest.update(
            f"{section.chunk_id}|{section.effective_date.isoformat()}|{section.status}|{section.text}\n".encode()
        )
    return digest.hexdigest()


async def _live_index(corpus_dir: Path) -> dict[str, Any]:
    sections = [section for section in load_corpus(corpus_dir) if section.status == "current"]
    settings = AzureSearchSettings.from_env()
    endpoint = os.environ.get("AZURE_OPENAI_ENDPOINT", "").strip()
    if not endpoint:
        raise RuntimeError("AZURE_OPENAI_ENDPOINT is required for live embedding calls.")
    embedder = AzureOpenAIEmbedder(endpoint=endpoint, deployment=settings.embedder_deployment)
    result = await index_policies_live(sections, embedder, settings)
    return {
        "generatedAtUtc": datetime.now(UTC).isoformat(),
        "mode": "live-azure-ai-search",
        "status": "succeeded",
        "corpus": corpus_stats(load_corpus(corpus_dir)).to_dict(),
        "index": result,
        "azure": {
            "searchEndpointHost": settings.endpoint.split("//")[-1].split("/")[0],
            "indexName": settings.index_name,
            "semanticRanker": settings.use_semantic,
            "embeddingDeployment": settings.embedder_deployment,
            "authentication": "Microsoft Entra ID (DefaultAzureCredential); no keys",
        },
    }


def _offline_report(corpus_dir: Path) -> dict[str, Any]:
    sections = load_corpus(corpus_dir)
    all_sections = load_corpus(corpus_dir, include_adversarial=True)
    current = [section for section in sections if section.status == "current"]
    documents: dict[str, dict[str, Any]] = {}
    for section in all_sections:
        entry = documents.setdefault(
            section.document_id,
            {
                "documentId": section.document_id,
                "title": section.title,
                "status": section.status,
                "authority": section.authority,
                "sourceType": section.source_type,
                "effectiveDate": section.effective_date.isoformat(),
                "sections": 0,
                "adversarial": section.is_adversarial,
            },
        )
        entry["sections"] += 1

    dimensions = 384  # HashingEmbedder default used by the local emulator
    definition = build_index_definition(os.environ.get("AZURE_AI_SEARCH_INDEX", "library-policy-sections"), dimensions)
    field_names = [field.name for field in definition.fields]
    return {
        "generatedAtUtc": datetime.now(UTC).isoformat(),
        "mode": "offline-dry-run",
        "status": "succeeded",
        "corpusDir": str(corpus_dir.relative_to(_repo_root())).replace("\\", "/"),
        "corpus": corpus_stats(all_sections).to_dict(),
        "indexedScope": (
            "current and superseded sections are non-adversarial; "
            "adversarial fixtures are excluded from the default index"
        ),
        "indexedSectionCountIfLive": len(sections),
        "currentSectionCountIfLive": len(current),
        "corpusDigestSha256": _corpus_digest(sections),
        "documents": sorted(documents.values(), key=lambda item: item["documentId"]),
        "azureIndexSchemaDraft": {
            "indexName": definition.name,
            "keyField": "chunk_id",
            "fields": field_names,
            "vectorDimensions": dimensions,
            "exampleAzureKey": azure_document_key("FIN-WAIVER-2026#4.2"),
            "note": (
                "Draft schema from build_index_definition(); live index creation is pending Azure access "
                "and is unverified."
            ),
        },
        "liveIndexingStatus": {
            "executed": False,
            "blockedBy": "Azure CLI is not logged in on the workstation; see docs/preflight.md.",
        },
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=["offline", "live"], default="offline")
    parser.add_argument("--corpus-dir", default=None)
    parser.add_argument("--json", default="docs/evidence/m2-policy-corpus.json")
    args = parser.parse_args(argv)

    root = _repo_root()
    corpus_dir = Path(args.corpus_dir) if args.corpus_dir else root / "data" / "policies"
    report_path = Path(args.json)

    if args.mode == "live":
        try:
            evidence = asyncio.run(_live_index(corpus_dir))
            report_path.parent.mkdir(parents=True, exist_ok=True)
            report_path.write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
        except Exception as exc:  # live requires Azure login; report the blocker without secrets
            failure = {
                "generatedAtUtc": datetime.now(UTC).isoformat(),
                "mode": "live-azure-ai-search",
                "status": "blocked",
                "errorType": type(exc).__name__,
                "error": str(exc)[:400],
            }
            report_path.parent.mkdir(parents=True, exist_ok=True)
            report_path.write_text(json.dumps(failure, indent=2) + "\n", encoding="utf-8")
            print(f"Live indexing did not run: {type(exc).__name__}: {str(exc)[:200]}")
            return 2
        print(f"Indexed {evidence['index']['documentsIndexed']} sections into {evidence['index']['index']}")
        return 0

    report = _offline_report(corpus_dir)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(
        f"Corpus dry run: {report['corpus']['documents']} documents, {report['corpus']['sections']} total sections, "
        f"{report['corpus']['currentSections']} current sections, {report['corpus']['supersededSections']} superseded, "
        f"{report['corpus']['adversarialSections']} adversarial fixtures (excluded from default index)."
    )
    print(f"Wrote {report_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
