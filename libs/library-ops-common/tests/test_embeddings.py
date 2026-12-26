"""Offline tests for embedding provider configuration (no Azure calls)."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from library_ops_common.embeddings import AzureOpenAIEmbedder, _async_key_provider, _openai_v1_base_url


def test_foundry_v1_base_url_detection() -> None:
    assert (
        _openai_v1_base_url("https://loa-foundry.services.ai.azure.com")
        == "https://loa-foundry.services.ai.azure.com/openai/v1/"
    )
    assert (
        _openai_v1_base_url("https://loa-foundry.services.ai.azure.com/api/projects/library-ops")
        == "https://loa-foundry.services.ai.azure.com/openai/v1/"
    )
    assert (
        _openai_v1_base_url("https://loa-foundry.services.ai.azure.com/openai/v1")
        == "https://loa-foundry.services.ai.azure.com/openai/v1/"
    )
    assert _openai_v1_base_url("https://loa.openai.azure.com") is None
    assert _openai_v1_base_url("https://loa.cognitiveservices.azure.com/") is None
    assert _openai_v1_base_url("http://localhost:8080") is None


async def test_async_key_provider_supports_sync_and_async_tokens() -> None:
    sync_provider = _async_key_provider(lambda: "sync-token")
    assert await sync_provider() == "sync-token"

    async def async_token() -> str:
        return "async-token"

    async_provider = _async_key_provider(async_token)
    assert await async_provider() == "async-token"


async def test_foundry_endpoint_uses_openai_v1_client(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict[str, Any] = {}

    class FakeEmbeddings:
        def __init__(self) -> None:
            self.calls: list[dict[str, Any]] = []

        async def create(self, **kwargs: Any) -> Any:
            self.calls.append(kwargs)
            data = [
                SimpleNamespace(index=index, embedding=[float(index), 1.0]) for index in range(len(kwargs["input"]))
            ]
            return SimpleNamespace(data=data)

    class FakeAsyncOpenAI:
        def __init__(self, **kwargs: Any) -> None:
            captured.update(kwargs)
            self.embeddings = FakeEmbeddings()

    import openai

    monkeypatch.setattr(openai, "AsyncOpenAI", FakeAsyncOpenAI)
    embedder = AzureOpenAIEmbedder(
        endpoint="https://loa-foundry.services.ai.azure.com",
        deployment="text-embedding-3-small",
        token_provider=lambda: "token-1",
    )

    vectors = await embedder.embed_texts(["alpha", "beta"])

    assert captured["base_url"] == "https://loa-foundry.services.ai.azure.com/openai/v1/"
    api_key = captured["api_key"]
    assert callable(api_key)
    assert await api_key() == "token-1"
    assert vectors == [[0.0, 1.0], [1.0, 1.0]]
    assert embedder.dimensions == 2
