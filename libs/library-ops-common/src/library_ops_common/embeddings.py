"""Embedding providers.

``HashingEmbedder`` is a deterministic offline feature-hashing emulator used for
local retrieval evaluation and CI. It is not a semantic model and must never be
described as Azure OpenAI or Foundry embeddings.

``AzureOpenAIEmbedder`` calls an approved Azure OpenAI-compatible embedding
deployment with Microsoft Entra ID (no API keys). It is imported lazily so
offline environments never require Azure SDK credentials.
"""

from __future__ import annotations

import hashlib
import math
from collections.abc import Callable, Sequence
from itertools import pairwise
from typing import Any, Protocol

from library_ops_common.text import tokenize


class Embedder(Protocol):
    """Minimal async embedding interface shared by local and Azure providers."""

    @property
    def name(self) -> str:
        """Stable provider identifier recorded in evaluation evidence."""

    @property
    def dimensions(self) -> int:
        """Vector length produced by the provider."""

    async def embed_texts(self, texts: Sequence[str]) -> list[list[float]]:
        """Return one embedding vector per input text, in order."""


def cosine_similarity(left: Sequence[float], right: Sequence[float]) -> float:
    """Cosine similarity of two equal-length vectors; returns 0.0 for zero vectors."""

    if len(left) != len(right):
        raise ValueError("Vectors must have the same length.")
    dot = sum(a * b for a, b in zip(left, right, strict=True))
    left_norm = math.sqrt(sum(a * a for a in left))
    right_norm = math.sqrt(sum(b * b for b in right))
    if left_norm == 0.0 or right_norm == 0.0:
        return 0.0
    return dot / (left_norm * right_norm)


class HashingEmbedder:
    """Deterministic offline embedding emulator using signed feature hashing.

    Tokens and adjacent token bigrams are hashed (BLAKE2b) into a fixed number
    of buckets with signs, then L2-normalized. Lexically similar texts land near
    each other, which is enough to exercise vector and hybrid retrieval paths in
    CI. It is not a neural embedding model.
    """

    def __init__(self, dimensions: int = 384) -> None:
        if dimensions < 32:
            raise ValueError("HashingEmbedder needs at least 32 dimensions.")
        self._dimensions = dimensions

    @property
    def name(self) -> str:
        return f"local-hashing-emulator-{self._dimensions}"

    @property
    def dimensions(self) -> int:
        return self._dimensions

    def embed_one(self, text: str) -> list[float]:
        vector = [0.0] * self._dimensions
        tokens = tokenize(text)
        features: list[tuple[str, float]] = [(token, 1.0) for token in tokens]
        features.extend((f"{left}_{right}", 0.5) for left, right in pairwise(tokens))
        for feature, weight in features:
            digest = hashlib.blake2b(feature.encode("utf-8"), digest_size=8).digest()
            bucket = int.from_bytes(digest[:4], "big") % self._dimensions
            sign = 1.0 if digest[4] & 1 else -1.0
            vector[bucket] += sign * weight

        norm = math.sqrt(sum(value * value for value in vector))
        if norm == 0.0:
            return vector
        return [value / norm for value in vector]

    async def embed_texts(self, texts: Sequence[str]) -> list[list[float]]:
        return [self.embed_one(text) for text in texts]


class AzureOpenAIEmbedder:
    """Embeddings from an Azure OpenAI-compatible deployment using Entra ID.

    ``token_provider`` is injected so callers can choose ``DefaultAzureCredential``
    (local developer ``az login``) or ``ManagedIdentityCredential`` (Container Apps).
    No API keys are accepted or stored. Live verification is pending Azure access.
    """

    def __init__(
        self,
        *,
        endpoint: str,
        deployment: str,
        token_provider: Callable[[], Any] | None = None,
        api_version: str = "2024-10-21",
        dimensions: int = 1536,
    ) -> None:
        self._endpoint = endpoint.rstrip("/")
        self._deployment = deployment
        self._token_provider = token_provider
        self._api_version = api_version
        self._dimensions = dimensions
        self._client: Any = None

    @property
    def name(self) -> str:
        return f"azure-openai:{self._deployment}"

    @property
    def dimensions(self) -> int:
        return self._dimensions

    def _get_client(self) -> Any:
        if self._client is None:
            from openai import AsyncAzureOpenAI

            token_provider = self._token_provider
            if token_provider is None:
                from azure.identity import DefaultAzureCredential, get_bearer_token_provider

                token_provider = get_bearer_token_provider(
                    DefaultAzureCredential(),
                    "https://cognitiveservices.azure.com/.default",
                )
            self._client = AsyncAzureOpenAI(
                azure_endpoint=self._endpoint,
                api_version=self._api_version,
                azure_ad_token_provider=token_provider,
            )
        return self._client

    async def embed_texts(self, texts: Sequence[str]) -> list[list[float]]:
        if not texts:
            return []
        client = self._get_client()
        vectors: list[list[float]] = []
        batch_size = 16
        for start in range(0, len(texts), batch_size):
            batch = list(texts[start : start + batch_size])
            response = await client.embeddings.create(model=self._deployment, input=batch)
            ordered = sorted(response.data, key=lambda item: item.index)
            vectors.extend(list(item.embedding) for item in ordered)
        if vectors:
            self._dimensions = len(vectors[0])
        return vectors
