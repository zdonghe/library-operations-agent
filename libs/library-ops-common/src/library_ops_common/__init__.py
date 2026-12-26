"""Shared building blocks for the Library Operations Agent Python services.

The module is intentionally free of any cloud call at import time. Azure adapters
import their SDKs lazily so offline CI and unit tests never need credentials.
"""

from library_ops_common.corpus import CorpusStats, PolicySection, load_corpus
from library_ops_common.embeddings import AzureOpenAIEmbedder, Embedder, HashingEmbedder, cosine_similarity
from library_ops_common.local_index import LocalPolicyIndex, RetrievalMode, RetrievedSection
from library_ops_common.observability import configure_observability, is_observability_enabled

__all__ = [
    "AzureOpenAIEmbedder",
    "CorpusStats",
    "Embedder",
    "HashingEmbedder",
    "LocalPolicyIndex",
    "PolicySection",
    "RetrievalMode",
    "RetrievedSection",
    "configure_observability",
    "cosine_similarity",
    "is_observability_enabled",
    "load_corpus",
]
