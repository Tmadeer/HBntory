"""The agent's only door to data: the Product MCP server over Streamable HTTP.

No database driver and no Product API client exist in this service. Every tool call is logged
(name, arguments, duration, outcome) without the customer's question.
"""

from __future__ import annotations

import json
import logging
import time
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Any, AsyncIterator, Protocol

import httpx
from mcp import Client
from mcp.shared.exceptions import MCPError

from .errors import McpUnavailable, ServiceFailure

log = logging.getLogger("ai_service.tools")


@dataclass
class ToolSpec:
    name: str
    description: str
    input_schema: dict[str, Any]


@dataclass
class ToolOutcome:
    ok: bool
    content: str                     # compact JSON handed to the model
    error_code: str | None = None


@dataclass
class ToolCallRecord:
    tool: str
    arguments: dict[str, Any]
    ok: bool
    duration_ms: int
    error_code: str | None = None

    def public(self) -> dict[str, Any]:
        return {"tool": self.tool, "arguments": self.arguments, "ok": self.ok,
                "duration_ms": self.duration_ms, "error_code": self.error_code}


class Toolbox(Protocol):
    specs: list[ToolSpec]

    async def call(self, name: str, arguments: dict[str, Any]) -> ToolOutcome: ...


def _compact(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"))


def _safe_args(arguments: dict[str, Any]) -> str:
    text = _compact(arguments)
    return text if len(text) <= 300 else text[:300] + "..."


@dataclass
class RecordingToolbox:
    """Wraps a toolbox: logs and records every call (used by the agent)."""

    inner: Toolbox
    records: list[ToolCallRecord] = field(default_factory=list)

    @property
    def specs(self) -> list[ToolSpec]:
        return self.inner.specs

    async def call(self, name: str, arguments: dict[str, Any]) -> ToolOutcome:
        started = time.perf_counter()
        try:
            outcome = await self.inner.call(name, arguments)
        except McpUnavailable:
            duration = int((time.perf_counter() - started) * 1000)
            self.records.append(ToolCallRecord(name, arguments, False, duration, "mcp_unavailable"))
            log.warning("tool_call tool=%s args=%s duration_ms=%d ok=false error=mcp_unavailable",
                        name, _safe_args(arguments), duration)
            raise
        duration = int((time.perf_counter() - started) * 1000)
        self.records.append(ToolCallRecord(name, arguments, outcome.ok, duration, outcome.error_code))
        log.info("tool_call tool=%s args=%s duration_ms=%d ok=%s error=%s",
                 name, _safe_args(arguments), duration, str(outcome.ok).lower(), outcome.error_code or "-")
        return outcome


class McpToolbox:
    def __init__(self, client: Client, specs: list[ToolSpec]):
        self._client = client
        self.specs = specs

    async def call(self, name: str, arguments: dict[str, Any]) -> ToolOutcome:
        if name not in {s.name for s in self.specs}:
            return ToolOutcome(False, _compact({"error": {"code": "unknown_tool", "message": f"No tool named {name}."}}),
                               "unknown_tool")
        try:
            result = await self._client.call_tool(name, arguments)
        except (httpx.HTTPError, MCPError, OSError) as exc:
            raise McpUnavailable(f"call_tool {name}: {type(exc).__name__}: {exc}") from exc
        data = result.structured_content
        if data is None:  # e.g. the SDK rejected arguments of the wrong type
            text = result.content[0].text if result.content else ""
            data = {"error": {"code": "invalid_input", "message": text[:500]}} if result.is_error else {"text": text}
        error_code = None
        if result.is_error:
            error_code = (data.get("error") or {}).get("code", "tool_error") if isinstance(data, dict) else "tool_error"
        return ToolOutcome(not result.is_error, _compact(data), error_code)


@asynccontextmanager
async def connect_mcp(url: str, timeout_s: float = 30.0) -> AsyncIterator[McpToolbox]:
    """One MCP connection per question (the server is stateless). Raises McpUnavailable."""
    try:
        async with Client(url, read_timeout_seconds=timeout_s) as client:
            listed = await client.list_tools()
            specs = [ToolSpec(t.name, t.description or "", t.input_schema or {"type": "object"}) for t in listed.tools]
            yield McpToolbox(client, specs)
    except ServiceFailure:
        raise  # raised by the agent inside the `async with` (LLM down, timeout, ...)
    except BaseExceptionGroup as group:
        # The SDK runs the transport in a task group: unwrap our own failures first.
        inner = _first_service_failure(group)
        if inner is not None:
            raise inner from None
        raise McpUnavailable(f"connect {url}: {group!r}") from group
    except (httpx.HTTPError, MCPError, OSError) as exc:
        raise McpUnavailable(f"connect {url}: {type(exc).__name__}: {exc}") from exc


def _first_service_failure(group: BaseExceptionGroup) -> ServiceFailure | None:
    for exc in group.exceptions:
        if isinstance(exc, ServiceFailure):
            return exc
        if isinstance(exc, BaseExceptionGroup):
            found = _first_service_failure(exc)
            if found is not None:
                return found
    return None
