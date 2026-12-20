"""Provider adapters: Ollama over a mocked HTTP transport, Anthropic with a stub client."""

import json
from types import SimpleNamespace

import anyio
import httpx
import pytest

from app.errors import LlmTimeout, LlmUnavailable
from app.llm import AnthropicProvider, OllamaProvider, ToolCall, ToolResult, make_provider
from app.config import Settings
from app.mcp_tools import ToolSpec

SPECS = [ToolSpec("get_product", "Get a product", {"type": "object", "properties": {"sku": {"type": "string"}}})]


def run(coro):
    return anyio.run(lambda: coro)


def ollama(handler):
    return OllamaProvider("http://ollama.test", "qwen2.5:7b", transport=httpx.MockTransport(handler))


def test_ollama_tool_call_round_trip():
    seen = []

    def handler(request):
        body = json.loads(request.content)
        seen.append(body)
        if len(seen) == 1:
            return httpx.Response(200, json={"message": {"role": "assistant", "content": "",
                "tool_calls": [{"function": {"name": "get_product", "arguments": {"sku": "HB-LAP-1001"}}}]}})
        return httpx.Response(200, json={"message": {"role": "assistant", "content": "799 USD"}})

    session = ollama(handler).start("SYS", "price?", SPECS)

    async def flow():
        turn = await session.next_turn()
        assert turn.tool_calls[0].name == "get_product" and turn.tool_calls[0].arguments == {"sku": "HB-LAP-1001"}
        session.add_tool_results([ToolResult(turn.tool_calls[0], '{"unit_price":799}', False)])
        return await session.next_turn()

    final = anyio.run(flow)
    assert final.text == "799 USD"
    first = seen[0]
    assert first["model"] == "qwen2.5:7b" and first["stream"] is False and first["options"]["temperature"] == 0
    assert first["messages"][0] == {"role": "system", "content": "SYS"}
    assert first["tools"][0]["function"]["name"] == "get_product"
    assert seen[1]["messages"][-1] == {"role": "tool", "tool_name": "get_product", "content": '{"unit_price":799}'}


def test_ollama_string_arguments_are_parsed():
    def handler(request):
        return httpx.Response(200, json={"message": {"role": "assistant", "content": "",
            "tool_calls": [{"function": {"name": "get_product", "arguments": "{\"sku\": \"HB-1\"}"}}]}})

    turn = anyio.run(ollama(handler).start("S", "q", SPECS).next_turn)
    assert turn.tool_calls[0].arguments == {"sku": "HB-1"}


@pytest.mark.parametrize(
    "handler, error",
    [(lambda r: (_ for _ in ()).throw(httpx.ConnectError("refused", request=r)), LlmUnavailable),
     (lambda r: (_ for _ in ()).throw(httpx.ReadTimeout("slow", request=r)), LlmTimeout),
     (lambda r: httpx.Response(404, json={"error": "model not found"}), LlmUnavailable),
     (lambda r: httpx.Response(500, text="boom"), LlmUnavailable)],
)
def test_ollama_failures(handler, error):
    with pytest.raises(error):
        anyio.run(ollama(handler).start("S", "q", SPECS).next_turn)


def test_ollama_check_detects_missing_model():
    provider = ollama(lambda r: httpx.Response(200, json={"models": [{"name": "llama3:8b"}]}))
    with pytest.raises(LlmUnavailable):
        anyio.run(provider.check)
    ok = ollama(lambda r: httpx.Response(200, json={"models": [{"name": "qwen2.5:7b"}]}))
    anyio.run(ok.check)


class StubMessagesPlain:
    def __init__(self, responses):
        self.responses = list(responses)
        self.requests = []

    async def create(self, **kwargs):
        self.requests.append(kwargs)
        return self.responses.pop(0)


def test_haiku_uses_plain_messages_without_fallbacks():
    done = SimpleNamespace(stop_reason="end_turn", content=[block(type="text", text="ok")])
    plain = StubMessagesPlain([done])
    client = SimpleNamespace(messages=plain, beta=SimpleNamespace(messages=None))
    turn = anyio.run(AnthropicProvider("claude-haiku-5-5", client=client).start("S", "q", SPECS).next_turn)
    assert turn.text == "ok"
    req = plain.requests[0]
    assert req["model"] == "claude-haiku-5-5" and "fallbacks" not in req and "betas" not in req
    assert req["output_config"] == {"effort": "medium"}


def test_default_anthropic_model_is_haiku():
    assert Settings().anthropic_model == "claude-haiku-5-5"


class StubMessages:
    def __init__(self, responses):
        self.responses = list(responses)
        self.requests = []

    async def create(self, **kwargs):
        self.requests.append(kwargs)
        return self.responses.pop(0)


def block(**kw):
    return SimpleNamespace(**kw)


def test_anthropic_session_sends_content_back_unchanged():
    thinking = block(type="thinking", thinking="", signature="sig")
    tool_use = block(type="tool_use", id="toolu_1", name="get_product", input={"sku": "HB-LAP-1001"})
    first = SimpleNamespace(stop_reason="tool_use", content=[thinking, tool_use])
    second = SimpleNamespace(stop_reason="end_turn", content=[block(type="text", text="799 USD")])
    messages = StubMessages([first, second])
    client = SimpleNamespace(beta=SimpleNamespace(messages=messages))
    provider = AnthropicProvider("claude-opus-5-5", client=client)
    session = provider.start("SYS", "price?", SPECS)

    async def flow():
        turn = await session.next_turn()
        assert turn.tool_calls == [ToolCall("toolu_1", "get_product", {"sku": "HB-LAP-1001"})]
        session.add_tool_results([ToolResult(turn.tool_calls[0], "{}", False)])
        return await session.next_turn()

    assert anyio.run(flow).text == "799 USD"
    req = messages.requests[1]
    assert req["model"] == "claude-opus-5-5" and req["system"] == "SYS"
    assert req["fallbacks"] == "default" and req["betas"] == ["server-side-fallback-2026-07-01"]
    assert req["messages"][1]["content"] == [thinking, tool_use]  # unchanged, thinking included
    assert req["messages"][2]["content"][0] == {"type": "tool_result", "tool_use_id": "toolu_1",
                                                "content": "{}", "is_error": False}


def test_anthropic_refusal_gives_empty_turn():
    refused = SimpleNamespace(stop_reason="refusal", content=[])
    client = SimpleNamespace(beta=SimpleNamespace(messages=StubMessages([refused])))
    turn = anyio.run(AnthropicProvider("claude-opus-5-5", client=client).start("S", "q", SPECS).next_turn)
    assert turn.text == "" and turn.tool_calls == []


def test_make_provider_switch():
    assert make_provider(Settings(llm_provider="ollama")).name == "ollama"
    with pytest.raises(ValueError):
        make_provider(Settings(llm_provider="other"))
