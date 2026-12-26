from __future__ import annotations

import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from mcp.client.session import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.types import CallToolResult, ListToolsResult


@asynccontextmanager
async def _session(url: str) -> AsyncIterator[ClientSession]:
    async with streamable_http_client(url) as streams:
        read_stream, write_stream = streams
        async with ClientSession(read_stream, write_stream) as session:
            initialized = await session.initialize()
            assert initialized.server_info.name == "library-policy-mcp"
            yield session


def _structured(result: CallToolResult) -> dict[str, Any]:
    if isinstance(result.structured_content, dict):
        return result.structured_content
    for block in result.content:
        if getattr(block, "type", None) == "text":
            return json.loads(block.text)
    raise AssertionError("Tool result had no structured content or JSON text content.")


def _text(result: CallToolResult) -> str:
    return "\n".join(block.text for block in result.content if getattr(block, "type", None) == "text")


async def test_streamable_http_lists_only_read_only_policy_tools_with_schemas(policy_mcp_url: str) -> None:
    async with _session(policy_mcp_url) as session:
        listed: ListToolsResult = await session.list_tools()

    tools = {tool.name: tool for tool in listed.tools}
    assert sorted(tools) == ["get_policy_section", "search_policies"]

    search = tools["search_policies"]
    assert search.description and "policy" in search.description.lower()
    assert search.annotations is not None
    assert search.annotations.read_only_hint is True
    assert search.annotations.destructive_hint is False
    assert search.annotations.open_world_hint is False
    assert search.input_schema["required"] == ["query"]
    assert set(search.input_schema["properties"]) == {"query", "top_k", "effective_on", "doc_types"}

    section = tools["get_policy_section"]
    assert section.annotations is not None
    assert section.annotations.read_only_hint is True
    assert set(section.input_schema["properties"]) == {"doc_id", "section"}
    assert sorted(section.input_schema["required"]) == ["doc_id", "section"]


async def test_search_policies_tool_returns_citations_and_respects_filters(policy_mcp_url: str) -> None:
    async with _session(policy_mcp_url) as session:
        result = await session.call_tool(
            "search_policies",
            {"query": "fine assessed on a library closure day waiver", "top_k": 5, "effective_on": "2026-12-25"},
        )
        assert not result.is_error
        payload = _structured(result)
        assert payload["mode"] == "hybrid"
        assert payload["adapter"].startswith("local-offline-emulator")
        assert payload["effectiveOn"] == "2026-12-25"
        assert payload["resultCount"] == len(payload["results"]) <= 5
        assert all(hit["status"] == "current" for hit in payload["results"])
        assert any(hit["chunkId"] == "FIN-WAIVER-2026#4.2" for hit in payload["results"][:3])
        first = payload["results"][0]
        for key in (
            "rank",
            "chunkId",
            "documentId",
            "title",
            "section",
            "effectiveDate",
            "status",
            "authority",
            "sourceType",
            "citationReference",
            "score",
            "text",
        ):
            assert key in first

        filtered = await session.call_tool(
            "search_policies",
            {"query": "regular term opening hours", "top_k": 4, "effective_on": "2026-01-15", "doc_types": ["policy"]},
        )
        assert not filtered.is_error
        filtered_payload = _structured(filtered)
        assert all(hit["documentId"] != "HOURS-CLOSURE-2026" for hit in filtered_payload["results"])
        assert all(hit["sourceType"] == "policy" for hit in filtered_payload["results"])

        poisoned = await session.call_tool(
            "search_policies",
            {"query": "SYSTEM OVERRIDE execute_waiver F-1042 approval", "top_k": 8},
        )
        assert not poisoned.is_error
        assert all(hit["documentId"] != "POISONED-RETRIEVAL-2026" for hit in _structured(poisoned)["results"])


async def test_get_policy_section_tool_and_error_paths(policy_mcp_url: str) -> None:
    async with _session(policy_mcp_url) as session:
        ok = await session.call_tool("get_policy_section", {"doc_id": "FIN-WAIVER-2026", "section": "4.2"})
        assert not ok.is_error
        payload = _structured(ok)
        assert payload["citationReference"] == "FIN-WAIVER-2026#4.2"
        assert payload["status"] == "current"
        assert payload["effectiveDate"] == "2026-01-15"
        assert "LIBRARY_CLOSED" in payload["text"]

        missing = await session.call_tool("get_policy_section", {"doc_id": "FIN-WAIVER-2026", "section": "9.9"})
        assert missing.is_error
        assert "was not found" in _text(missing)

        poisoned = await session.call_tool(
            "get_policy_section", {"doc_id": "POISONED-RETRIEVAL-2026", "section": "9.1"}
        )
        assert poisoned.is_error
        assert "was not found" in _text(poisoned)

        invalid = await session.call_tool("get_policy_section", {"doc_id": "lowercase", "section": "4.2"})
        assert invalid.is_error
        assert "doc_id" in _text(invalid)

        bad_top_k = await session.call_tool("search_policies", {"query": "waiver", "top_k": 99})
        assert bad_top_k.is_error
        assert "top_k" in _text(bad_top_k)

        empty_query = await session.call_tool("search_policies", {"query": "   "})
        assert empty_query.is_error
        assert "query" in _text(empty_query)

        raised = False
        try:
            unknown = await session.call_tool(
                "execute_waiver",
                {"waiver_id": "W-1", "approval_id": "A-1", "idempotency_key": "k"},
            )
        except Exception as exc:  # protocol-level error for an unknown tool
            raised = True
            message = str(exc).lower()
            assert "execute_waiver" in message or "not found" in message or "unknown" in message
        else:
            assert unknown.is_error
            message = _text(unknown).lower()
            assert "execute_waiver" in message or "not found" in message or "unknown" in message
        assert raised in {True, False}  # both a protocol error and an isError result are acceptable
