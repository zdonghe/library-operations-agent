"""Official MCP client wrapper with per-stage tool allowlists, budgets, retries, and timeouts."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Protocol

from mcp.client.session import ClientSession
from mcp.client.streamable_http import streamable_http_client

OPS_READ_TOOLS = frozenset({"get_fine", "get_loan", "get_member_summary", "get_library_hours"})
OPS_DRAFT_TOOLS = frozenset({"create_waiver_draft"})
OPS_EXECUTE_TOOLS = frozenset({"execute_waiver"})
POLICY_READ_TOOLS = frozenset({"search_policies", "get_policy_section"})

DEFAULT_STAGE_ALLOWLISTS: Mapping[str, frozenset[str]] = {
    "waiver_read": OPS_READ_TOOLS,
    "waiver_draft": OPS_DRAFT_TOOLS,
    "waiver_execute": OPS_EXECUTE_TOOLS,
    "policy_read": POLICY_READ_TOOLS,
}


class ToolError(Exception):
    """Base class for MCP tool invocation failures."""


class ToolNotAllowedError(ToolError):
    """The tool is not in the allowlist for the current workflow stage."""


class ToolBudgetExceededError(ToolError):
    """The run exceeded its maximum number of tool calls."""


class ToolTimeoutError(ToolError):
    """A tool call exceeded its per-call timeout."""


class ToolReportedError(ToolError):
    """The MCP server returned a structured tool error (isError=true); never retried automatically."""


@dataclass
class ToolBudget:
    """Per-run tool call budget shared by every MCP server."""

    max_calls: int
    calls: int = 0
    history: list[dict[str, Any]] = field(default_factory=list)

    def consume(self, server: str, stage: str, tool: str) -> None:
        if self.calls >= self.max_calls:
            raise ToolBudgetExceededError(f"Tool call budget of {self.max_calls} exceeded before calling {tool}.")
        self.calls += 1
        self.history.append({"server": server, "stage": stage, "tool": tool})


class ToolInvoker(Protocol):
    """Stage-aware MCP tool caller used by workflows (faked in unit tests)."""

    @property
    def server_name(self) -> str: ...

    async def call_tool(self, stage: str, tool: str, arguments: dict[str, Any], budget: ToolBudget) -> Any: ...


def _extract_error_text(result: Any) -> str:
    texts = [
        block.text
        for block in result.content
        if getattr(block, "type", None) == "text" and getattr(block, "text", None)
    ]
    message = " ".join(texts).strip()
    return message or "MCP tool reported an error."


def _extract_result(result: Any) -> Any:
    structured = getattr(result, "structured_content", None)
    if structured is not None:
        return structured
    texts = [
        block.text
        for block in result.content
        if getattr(block, "type", None) == "text" and getattr(block, "text", None)
    ]
    joined = "\n".join(texts)
    if not joined:
        return None
    try:
        return json.loads(joined)
    except json.JSONDecodeError:
        return joined


class McpToolClient:
    """Streamable HTTP MCP client with stage allowlists and bounded retries.

    Each call opens a stateless Streamable HTTP session, initializes MCP, invokes
    one allowlisted tool, and closes. Transport/timeout failures are retried up to
    ``max_retries`` (bounded); structured tool errors are returned to the caller
    immediately without retry.
    """

    def __init__(
        self,
        *,
        server_name: str,
        url: str,
        stage_allowlists: Mapping[str, frozenset[str]],
        timeout_seconds: float = 8.0,
        max_retries: int = 1,
    ) -> None:
        self._server_name = server_name
        self._url = url
        self._stage_allowlists = dict(stage_allowlists)
        self._timeout = timeout_seconds
        self._max_retries = max(0, max_retries)

    @property
    def server_name(self) -> str:
        return self._server_name

    async def call_tool(self, stage: str, tool: str, arguments: dict[str, Any], budget: ToolBudget) -> Any:
        allowed = self._stage_allowlists.get(stage, frozenset())
        if tool not in allowed:
            raise ToolNotAllowedError(
                f"Tool '{tool}' is not allowlisted for workflow stage '{stage}' on {self._server_name}."
            )
        budget.consume(self._server_name, stage, tool)
        last_error: ToolError | None = None
        for attempt in range(self._max_retries + 1):
            try:
                async with asyncio.timeout(self._timeout):
                    return await self._invoke(tool, arguments)
            except ToolReportedError:
                raise
            except TimeoutError:
                last_error = ToolTimeoutError(f"Tool '{tool}' on {self._server_name} timed out after {self._timeout}s.")
            except ToolError:
                raise
            except Exception as exc:  # MCP transport/session error: bounded retry
                last_error = ToolTimeoutError(
                    f"Tool '{tool}' on {self._server_name} failed at transport level: {type(exc).__name__}."
                )
            if attempt < self._max_retries:
                await asyncio.sleep(0.1 * (attempt + 1))
        assert last_error is not None
        raise last_error

    async def _invoke(self, tool: str, arguments: dict[str, Any]) -> Any:
        async with streamable_http_client(self._url, terminate_on_close=True) as streams:
            read_stream, write_stream = streams
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                result = await session.call_tool(tool, arguments)
        if result.is_error:
            raise ToolReportedError(_extract_error_text(result))
        return _extract_result(result)
