"""Fake LLM (scripted turns) + fake MCP toolbox: unit tests need no model, no Docker, no network."""

from __future__ import annotations

import json
from contextlib import asynccontextmanager
from typing import Any, Callable

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.errors import LlmUnavailable, McpUnavailable
from app.llm import LlmTurn, ToolCall, ToolResult
from app.main import create_app
from app.mcp_tools import ToolOutcome, ToolSpec

TOOL_NAMES = ["list_products", "get_product", "search_products", "list_branches", "get_stock_by_branch",
              "get_low_stock", "find_branches_with_product", "find_branches_for_order"]

CANNED = {
    "get_product": {"sku": "HB-LAP-1001", "name": "Holberton Student Laptop 14", "unit_price": 799.0},
    "search_products": {"query": "ssd", "count": 1, "products": [{"sku": "HB-SSD-7101", "name": "External SSD 1TB"}]},
    "find_branches_with_product": {"sku": "HB-SSD-7101", "total_quantity": 19,
                                   "branches": [{"name": "Dammam Waterfront", "quantity": 15}]},
    "get_stock_by_branch": {"branch": {"branch_id": 2, "name": "Jeddah Corniche"}, "count": 1,
                            "items": [{"sku": "HB-KBD-4101", "quantity": 3}]},
    "list_products": {"count": 1, "products": [{"sku": "HB-KBD-4101", "name": "Mechanical Keyboard EN"}]},
    "get_low_stock": {"branch": {"branch_id": 1, "name": "Riyadh Center"}, "threshold": 3, "count": 1,
                      "items": [{"sku": "HB-MSE-4201", "quantity": 1}]},
    "find_branches_for_order": {"single_branch_available": True, "summary": "These branches have the whole order: Riyadh Center."},
}


class FakeToolbox:
    def __init__(self, errors: dict[str, str] | None = None):
        self.specs = [ToolSpec(n, f"{n} description", {"type": "object"}) for n in TOOL_NAMES]
        self.errors = errors or {}
        self.calls: list[tuple[str, dict]] = []

    async def call(self, name: str, arguments: dict[str, Any]) -> ToolOutcome:
        self.calls.append((name, arguments))
        if name in self.errors:
            code = self.errors[name]
            payload = {"error": {"code": code, "message": "The product catalog is unavailable. do not guess", "retryable": True}}
            return ToolOutcome(False, json.dumps(payload), code)
        return ToolOutcome(True, json.dumps(CANNED.get(name, {"ok": True})))


class FakeSession:
    def __init__(self, provider: FakeProvider, question: str):
        self.provider = provider
        self.question = question
        self.tool_results: list[ToolResult] = []
        self.notes: list[str] = []

    async def next_turn(self) -> LlmTurn:
        self.provider.turns_served += 1
        step = self.provider.script(self)
        if hasattr(step, "__await__"):  # async scripts (e.g. a slow model)
            step = await step
        if isinstance(step, Exception):
            raise step
        return step

    def add_tool_results(self, results: list[ToolResult]) -> None:
        self.tool_results.extend(results)

    def add_user_note(self, text: str) -> None:
        self.notes.append(text)


class FakeProvider:
    """`script(session) -> LlmTurn | Exception` decides each turn from what the session has seen."""

    name = "fake"
    model = "fake-model"

    def __init__(self, script: Callable[[FakeSession], LlmTurn | Exception]):
        self.script = script
        self.sessions: list[FakeSession] = []
        self.turns_served = 0
        self.check_error: Exception | None = None

    def start(self, system: str, question: str, tools: list[ToolSpec]) -> FakeSession:
        self.system = system
        session = FakeSession(self, question)
        self.sessions.append(session)
        return session

    async def check(self) -> None:
        if self.check_error:
            raise self.check_error


def call(name: str, **args) -> ToolCall:
    return ToolCall(id=f"c-{name}", name=name, arguments=args)


def two_step(first_calls: list[ToolCall], final_text: str):
    """Turn 1: call tools. Turn 2: answer."""

    def script(session: FakeSession):
        if not session.tool_results:
            return LlmTurn(text="", tool_calls=first_calls)
        return LlmTurn(text=final_text)

    return script


def make_client(script, toolbox: FakeToolbox | None = None, mcp_down: bool = False, debug: bool = True,
                **settings_overrides):
    toolbox = toolbox or FakeToolbox()
    provider = FakeProvider(script)

    @asynccontextmanager
    async def connector():
        if mcp_down:
            raise McpUnavailable("connection refused")
        yield toolbox

    settings = Settings(debug=debug, **settings_overrides)
    app = create_app(settings=settings, provider=provider, mcp_connector=connector)
    return TestClient(app), provider, toolbox


@pytest.fixture
def llm_down_error():
    return LlmUnavailable("ollama not reachable")
