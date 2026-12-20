"""Groq provider (OpenAI-compatible) with a fake HTTP transport: no network, no real key."""

import json

import httpx
import pytest

from app.config import Settings
from app.errors import LlmRateLimited, LlmUnavailable
from app.llm import GroqProvider, ToolCall, ToolResult, make_provider
from app.mcp_tools import ToolSpec
from tests.conftest import make_client

pytestmark = pytest.mark.anyio

TOOLS = [ToolSpec("find_branches_with_product", "Which branches have this product", {"type": "object"})]


@pytest.fixture
def anyio_backend():
    return "asyncio"


def completion(content="", tool_calls=None):
    message = {"role": "assistant", "content": content}
    if tool_calls:
        message["tool_calls"] = tool_calls
    return {"choices": [{"message": message, "finish_reason": "tool_calls" if tool_calls else "stop"}]}


def provider_with(responses, sleeps=None, key="test-key"):
    """Serve the given httpx.Response objects in order; record requests and sleeps."""
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return responses.pop(0)

    async def fake_sleep(seconds):
        if sleeps is not None:
            sleeps.append(seconds)

    provider = GroqProvider(key, "qwen/qwen3.8-27b", transport=httpx.MockTransport(handler), sleep=fake_sleep)
    return provider, seen


async def test_tool_call_then_answer_in_openai_format():
    call = {"id": "call_1", "type": "function",
            "function": {"name": "find_branches_with_product", "arguments": "{\"sku\": \"HB-SSD-7101\"}"}}
    provider, seen = provider_with([
        httpx.Response(200, json=completion(tool_calls=[call])),
        httpx.Response(200, json=completion("<think>plan</think>Dammam Waterfront: 15")),
    ])
    session = provider.start("system prompt", "أي فرع فيه HB-SSD-7101؟", TOOLS)

    turn = await session.next_turn()
    assert turn.tool_calls == [ToolCall("call_1", "find_branches_with_product", {"sku": "HB-SSD-7101"})]
    session.add_tool_results([ToolResult(turn.tool_calls[0], "{\"branches\": []}", False)])
    turn = await session.next_turn()
    assert turn.text == "Dammam Waterfront: 15" and not turn.tool_calls  # <think> removed

    first, second = (json.loads(r.content) for r in seen)
    assert seen[0].url.path == "/openai/v1/chat/completions"
    assert seen[0].headers["authorization"] == "Bearer test-key"
    assert first["model"] == "qwen/qwen3.8-27b" and first["max_tokens"] == 700 and first["temperature"] == 0
    assert first["tools"][0]["function"]["name"] == "find_branches_with_product"
    # The tool result goes back as role "tool" with its call id, and without a "name" field (Groq: 400).
    assert second["messages"][2]["tool_calls"][0]["id"] == "call_1"
    assert second["messages"][3] == {"role": "tool", "tool_call_id": "call_1", "content": "{\"branches\": []}"}
    assert all("name" not in m for m in second["messages"])


async def test_short_rate_limit_is_waited_out_and_retried():
    sleeps = []
    provider, seen = provider_with([
        httpx.Response(429, headers={"retry-after": "3"}, json={"error": {"message": "Rate limit reached"}}),
        httpx.Response(200, json=completion("ok")),
    ], sleeps)
    turn = await provider.start("s", "q", TOOLS).next_turn()
    assert turn.text == "ok" and sleeps == [3.0] and len(seen) == 2


async def test_long_rate_limit_gives_a_clear_error():
    provider, seen = provider_with([httpx.Response(429, headers={"retry-after": "45"}, json={"error": {"message": "x"}})])  # > 30 s
    with pytest.raises(LlmRateLimited):
        await provider.start("s", "q", TOOLS).next_turn()
    assert len(seen) == 1  # not retried: too long to wait inside one question


async def test_rate_limit_retries_are_limited():
    sleeps = []
    provider, seen = provider_with([httpx.Response(429, headers={"retry-after": "1"}, json={}) for _ in range(4)], sleeps)
    with pytest.raises(LlmRateLimited):
        await provider.start("s", "q", TOOLS).next_turn()
    assert len(seen) == 4 and sleeps == [1.0, 1.0, 1.0]


async def test_request_too_large_is_not_retried():
    body = {"error": {"message": "Request too large for model on output tokens per minute (OTPM): Limit 1000"}}
    provider, seen = provider_with([httpx.Response(429, headers={"retry-after": "2"}, json=body)])
    with pytest.raises(LlmRateLimited):
        await provider.start("s", "q", TOOLS).next_turn()
    assert len(seen) == 1


async def test_rejected_key_and_missing_key():
    provider, _ = provider_with([httpx.Response(401, json={"error": {"message": "Invalid API Key"}})])
    with pytest.raises(LlmUnavailable):
        await provider.start("s", "q", TOOLS).next_turn()
    provider, seen = provider_with([], key="")
    with pytest.raises(LlmUnavailable):
        await provider.check()
    assert seen == []  # no request without a key


async def test_malformed_tool_call_is_asked_again_once():
    provider, seen = provider_with([
        httpx.Response(400, json={"error": {"code": "tool_use_failed", "message": "Failed to call a function"}}),
        httpx.Response(200, json=completion("ok")),
    ])
    assert (await provider.start("s", "q", TOOLS).next_turn()).text == "ok" and len(seen) == 2


async def test_tool_retry_does_not_use_up_rate_limit_retries():
    sleeps = []
    provider, seen = provider_with([
        httpx.Response(400, json={"error": {"code": "tool_use_failed"}}),
        httpx.Response(429, headers={"retry-after": "2"}, json={}),
        httpx.Response(200, json=completion("ok")),
    ], sleeps)
    assert (await provider.start("s", "q", TOOLS).next_turn()).text == "ok"
    assert len(seen) == 3 and sleeps == [2.0]


async def test_health_check():
    provider, seen = provider_with([httpx.Response(200, json={"id": "qwen/qwen3.8-27b"})])
    await provider.check()
    assert seen[0].url.path == "/openai/v1/models/qwen/qwen3.8-27b"
    provider, _ = provider_with([httpx.Response(404, json={"error": {"message": "model not found"}})])
    with pytest.raises(LlmUnavailable):
        await provider.check()


def test_settings_and_factory():
    settings = Settings(llm_provider="groq", groq_api_key="secret-value")
    assert make_provider(settings).name == "groq"
    assert "secret-value" not in repr(settings)  # the key is never printed with the settings


def test_rate_limit_reaches_the_customer_as_a_clear_429():
    def script(_session):
        raise LlmRateLimited("groq rate limited (retry-after=45)")

    client, _, _ = make_client(script)
    response = client.post("/api/ask", json={"question": "أي فرع فيه HB-SSD-7101؟"})
    assert response.status_code == 429
    data = response.json()
    assert data["error"]["code"] == "llm_rate_limited"
    assert "مشغولة" in data["error"]["message"] and "retry-after" not in json.dumps(data)
