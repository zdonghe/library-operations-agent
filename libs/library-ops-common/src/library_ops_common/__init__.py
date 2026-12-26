"""Shared building blocks for the Library Operations Agent Python services.

The module is intentionally free of any cloud call at import time. Azure adapters
import their SDKs lazily so offline CI and unit tests never need credentials.
"""

from library_ops_common.corpus import CorpusStats, PolicySection, load_corpus
from library_ops_common.embeddings import AzureOpenAIEmbedder, Embedder, HashingEmbedder, cosine_similarity
from library_ops_common.local_index import LocalPolicyIndex, RetrievalMode, RetrievedSection

__all__ = [
    "AzureOpenAIEmbedder",
    "CorpusStats",
    "Embedder",
    "HashingEmbedder",
    "LocalPolicyIndex",
    "PolicySection",
    "RetrievalMode",
    "RetrievedSection",
    "cosine_similarity",
    "load_corpus",
]
