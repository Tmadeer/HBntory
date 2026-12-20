"""Switchable model providers (LLM_PROVIDER=ollama | anthropic | groq).

Each provider keeps the conversation in its own native format (a session), because the APIs
differ: Ollama takes OpenAI-style function calls; Groq is OpenAI-compatible (chat completions);
Claude returns content blocks that must be sent back unchanged (including thinking blocks).
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import uuid
from dataclasses import dataclass, field
from typing import Any, Protocol

import httpx

from .config import Settings
from .errors import LlmRateLimited, LlmTimeout, LlmUnavailable
from .mcp_tools import ToolSpec

log = logging.getLogger("ai_service.llm")


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]


@dataclass
class LlmTurn:
    text: str
    tool_calls: list[ToolCall] = field(default_factory=list)


@dataclass
class ToolResult:
    call: ToolCall
    content: str
    is_error: bool


class LlmSession(Protocol):
    async def next_turn(self) -> LlmTurn: ...
    def add_tool_results(self, results: list[ToolResult]) -> None: ...
    def add_user_note(self, text: str) -> None: ...


class LlmProvider(Protocol):
    name: str

    def start(self, system: str, question: str, tools: list[ToolSpec]) -> LlmSession: ...
    async def check(self) -> None: ...


# --- Ollama ------------------------------------------------------------------------------------


class OllamaProvider:
    name = "ollama"

    def __init__(self, base_url: str, model: str, num_ctx: int = 8192, timeout_s: float = 180.0,
                 transport: httpx.AsyncBaseTransport | None = None, think: bool | None = None):
        self.model = model
        self.num_ctx = num_ctx
        self.think = think  # None: not sent. False: turn off "thinking" on models that have it (qwen3)
        self._http = httpx.AsyncClient(base_url=base_url, timeout=httpx.Timeout(timeout_s, connect=3.0),
                                       transport=transport)

    def start(self, system: str, question: str, tools: list[ToolSpec]) -> OllamaSession:
        return OllamaSession(self, system, question, tools)

    async def check(self) -> None:
        try:
            response = await self._http.get("/api/tags")
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise LlmUnavailable(f"ollama not reachable: {exc!r}") from exc
        names = {m.get("name") for m in response.json().get("models", [])}
        if self.model not in names and f"{self.model}:latest" not in names:
            raise LlmUnavailable(f"ollama model {self.model!r} is not pulled")

    async def chat(self, payload: dict[str, Any]) -> dict[str, Any]:
        try:
            response = await self._http.post("/api/chat", json=payload)
        except httpx.TimeoutException as exc:
            raise LlmTimeout(f"ollama: {exc!r}") from exc
        except httpx.HTTPError as exc:
            raise LlmUnavailable(f"ollama not reachable: {exc!r}") from exc
        if response.status_code == 404:
            raise LlmUnavailable(f"ollama model {self.model!r} not found (run: ollama pull {self.model})")
        if response.status_code != 200:
            raise LlmUnavailable(f"ollama HTTP {response.status_code}: {response.text[:200]}")
        return response.json()


class OllamaSession:
    def __init__(self, provider: OllamaProvider, system: str, question: str, tools: list[ToolSpec]):
        self.provider = provider
        self.messages: list[dict[str, Any]] = [
            {"role": "system", "content": system},
            {"role": "user", "content": question},
        ]
        self.tools = [
            {"type": "function", "function": {"name": t.name, "description": t.description, "parameters": t.input_schema}}
            for t in tools
        ]

    async def next_turn(self) -> LlmTurn:
        payload = {
            "model": self.provider.model,
            "messages": self.messages,
            "tools": self.tools,
            "stream": False,
            "keep_alive": "30m",
            "options": {"temperature": 0, "num_ctx": self.provider.num_ctx},
        }
        if self.provider.think is not None:
            payload["think"] = self.provider.think
        body = await self.provider.chat(payload)
        message = body.get("message") or {}
        self.messages.append({k: v for k, v in message.items() if k in ("role", "content", "tool_calls")})
        calls = []
        for raw in message.get("tool_calls") or []:
            fn = raw.get("function") or {}
            args = fn.get("arguments") or {}
            if isinstance(args, str):  # some models return a JSON string
                try:
                    args = json.loads(args)
                except ValueError:
                    args = {}
            calls.append(ToolCall(id=raw.get("id") or uuid.uuid4().hex[:8], name=fn.get("name", ""), arguments=args))
        return LlmTurn(text=(message.get("content") or "").strip(), tool_calls=calls)

    def add_tool_results(self, results: list[ToolResult]) -> None:
        for r in results:
            self.messages.append({"role": "tool", "tool_name": r.call.name, "content": r.content})

    def add_user_note(self, text: str) -> None:
        self.messages.append({"role": "user", "content": text})


# --- Anthropic (Claude) ------------------------------------------------------------------------


# Models that accept the server-side refusal fallback (fallbacks="default").
FALLBACK_MODELS = {"claude-opus-5-5", "claude-opus-5", "claude-sonnet-5-5", "claude-fable-5-2", "claude-fable-5-1"}


class AnthropicProvider:
    name = "anthropic"

    def __init__(self, model: str, effort: str = "medium", timeout_s: float = 180.0, client: Any = None):
        import anthropic

        self._anthropic = anthropic
        self.model = model
        self.effort = effort
        # Credentials: ANTHROPIC_API_KEY (or an `ant auth login` profile on a developer machine).
        self.client = client or anthropic.AsyncAnthropic(timeout=timeout_s, max_retries=2)

    def start(self, system: str, question: str, tools: list[ToolSpec]) -> AnthropicSession:
        return AnthropicSession(self, system, question, tools)

    async def check(self) -> None:
        try:
            await self.client.models.retrieve(self.model)
        except self._anthropic.APIError as exc:
            raise LlmUnavailable(f"anthropic: {type(exc).__name__}") from exc

    async def create(self, **kwargs: Any) -> Any:
        a = self._anthropic
        try:
            if self.model in FALLBACK_MODELS:
                # Server-side refusal fallback (beta): on a policy decline the API retries on a
                # fallback model inside the same call.
                return await self.client.beta.messages.create(
                    model=self.model,
                    max_tokens=16000,
                    output_config={"effort": self.effort},
                    betas=["server-side-fallback-2026-07-01"],
                    fallbacks="default",
                    **kwargs,
                )
            # Models without server-side fallback (e.g. Claude Haiku 5.5): a refusal ends the turn
            # and the agent answers "not verified".
            return await self.client.messages.create(
                model=self.model,
                max_tokens=16000,
                output_config={"effort": self.effort},
                **kwargs,
            )
        except a.APITimeoutError as exc:
            raise LlmTimeout("anthropic timeout") from exc
        except (a.AuthenticationError, a.PermissionDeniedError) as exc:
            raise LlmUnavailable("anthropic credentials missing or rejected") from exc
        except a.RateLimitError as exc:
            raise LlmUnavailable("anthropic rate limited") from exc
        except a.APIStatusError as exc:
            raise LlmUnavailable(f"anthropic HTTP {exc.status_code}") from exc
        except a.APIConnectionError as exc:
            raise LlmUnavailable("anthropic not reachable") from exc
        except a.AnthropicError as exc:  # e.g. no credentials configured at all
            raise LlmUnavailable(f"anthropic: {type(exc).__name__}") from exc


class AnthropicSession:
    def __init__(self, provider: AnthropicProvider, system: str, question: str, tools: list[ToolSpec]):
        self.provider = provider
        self.system = system
        self.messages: list[dict[str, Any]] = [{"role": "user", "content": question}]
        self.tools = [{"name": t.name, "description": t.description, "input_schema": t.input_schema} for t in tools]
        self._pending_note: str | None = None

    async def next_turn(self) -> LlmTurn:
        response = await self.provider.create(system=self.system, tools=self.tools, messages=self.messages)
        # Append the content unchanged (thinking blocks included) for the next turn.
        self.messages.append({"role": "assistant", "content": response.content})
        if response.stop_reason == "refusal":
            return LlmTurn(text="")
        text = "".join(b.text for b in response.content if b.type == "text").strip()
        calls = [ToolCall(id=b.id, name=b.name, arguments=dict(b.input or {}))
                 for b in response.content if b.type == "tool_use"]
        return LlmTurn(text=text, tool_calls=calls)

    def add_tool_results(self, results: list[ToolResult]) -> None:
        # All results of one turn go back in a single user message.
        self.messages.append({"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": r.call.id, "content": r.content, "is_error": r.is_error}
            for r in results
        ]})

    def add_user_note(self, text: str) -> None:
        self.messages.append({"role": "user", "content": text})


# --- Groq (OpenAI-compatible cloud API) ----------------------------------------------------------

THINK_RE = re.compile(r"<think>.*?</think>", re.DOTALL)


class GroqProvider:
    """Groq's OpenAI-compatible chat completions API (https://api.groq.com/openai/v1).

    Free tier limits are small (per minute: requests, input tokens and output tokens). A 429 with
    a short retry-after is waited out and retried; a longer one becomes LlmRateLimited, which the
    customer sees as "busy, try again in a minute". `max_tokens` is kept below the per-minute
    output-token limit, otherwise Groq refuses every request as "Request too large".
    """

    name = "groq"

    def __init__(self, api_key: str, model: str, base_url: str = "https://api.groq.com/openai/v1",
                 max_tokens: int = 700, timeout_s: float = 60.0, max_retry_wait_s: float = 30.0,
                 retries: int = 3, tool_retries: int = 1, transport: httpx.AsyncBaseTransport | None = None,
                 sleep=asyncio.sleep):
        self.api_key = (api_key or "").strip()
        self.model = model
        self.max_tokens = max_tokens
        self.max_retry_wait_s = max_retry_wait_s
        self.retries = retries              # waits on 429 (per model call)
        self.tool_retries = tool_retries    # re-asks after a malformed tool call (400 tool_use_failed)
        self._sleep = sleep
        self._http = httpx.AsyncClient(base_url=base_url.rstrip("/"), timeout=httpx.Timeout(timeout_s, connect=5.0),
                                       transport=transport,
                                       headers={"Authorization": f"Bearer {self.api_key}"})

    def start(self, system: str, question: str, tools: list[ToolSpec]) -> GroqSession:
        return GroqSession(self, system, question, tools)

    def _require_key(self) -> None:
        if not self.api_key:
            raise LlmUnavailable("GROQ_API_KEY is not set")

    async def check(self) -> None:
        self._require_key()
        try:
            response = await self._http.get(f"/models/{self.model}")
        except httpx.HTTPError as exc:
            raise LlmUnavailable(f"groq not reachable: {exc!r}") from exc
        if response.status_code in (401, 403):
            raise LlmUnavailable("groq key missing or rejected")
        if response.status_code == 404:
            raise LlmUnavailable(f"groq model {self.model!r} not found")
        if response.status_code == 429:
            raise LlmRateLimited("groq rate limited (health check)")
        if response.status_code != 200:
            raise LlmUnavailable(f"groq HTTP {response.status_code}")

    @staticmethod
    def _retry_after(response: httpx.Response) -> float | None:
        value = response.headers.get("retry-after")
        try:
            return float(value) if value is not None else None
        except ValueError:
            return None

    async def chat(self, payload: dict[str, Any]) -> dict[str, Any]:
        self._require_key()
        attempt = 0
        tool_attempt = 0
        while True:
            try:
                response = await self._http.post("/chat/completions", json=payload)
            except httpx.TimeoutException as exc:
                raise LlmTimeout(f"groq: {exc!r}") from exc
            except httpx.HTTPError as exc:
                raise LlmUnavailable(f"groq not reachable: {exc!r}") from exc
            if response.status_code == 200:
                return response.json()
            if response.status_code in (401, 403):
                raise LlmUnavailable("groq key missing or rejected")
            if response.status_code == 429:
                wait = self._retry_after(response)
                detail = response.text[:300]
                if "request too large" in detail.lower():
                    # One request needs more tokens than the per-minute limit: waiting will not help.
                    raise LlmRateLimited(f"groq request too large for the free tier: {detail}")
                if attempt < self.retries and wait is not None and wait <= self.max_retry_wait_s:
                    attempt += 1
                    log.warning("groq rate limited, retrying in %.1fs (attempt %d)", wait, attempt)
                    await self._sleep(wait)
                    continue
                raise LlmRateLimited(f"groq rate limited (retry-after={wait}): {detail}")
            if response.status_code == 400 and "tool_use_failed" in response.text and tool_attempt < self.tool_retries:
                # The model produced a malformed tool call: asking again usually works.
                tool_attempt += 1
                log.warning("groq tool_use_failed, asking again (attempt %d)", tool_attempt)
                continue
            raise LlmUnavailable(f"groq HTTP {response.status_code}: {response.text[:200]}")


class GroqSession:
    def __init__(self, provider: GroqProvider, system: str, question: str, tools: list[ToolSpec]):
        self.provider = provider
        self.messages: list[dict[str, Any]] = [
            {"role": "system", "content": system},
            {"role": "user", "content": question},
        ]
        self.tools = [
            {"type": "function", "function": {"name": t.name, "description": t.description, "parameters": t.input_schema}}
            for t in tools
        ]

    async def next_turn(self) -> LlmTurn:
        body = await self.provider.chat({
            "model": self.provider.model,
            "messages": self.messages,
            "tools": self.tools,
            "temperature": 0,
            "max_tokens": self.provider.max_tokens,
        })
        choices = body.get("choices") or [{}]
        message = choices[0].get("message") or {}
        raw_calls = message.get("tool_calls") or []
        # Only role/content/tool_calls go back (Groq rejects unknown fields such as "name").
        kept: dict[str, Any] = {"role": "assistant", "content": message.get("content") or ""}
        if raw_calls:
            kept["tool_calls"] = raw_calls
        self.messages.append(kept)
        calls = []
        for raw in raw_calls:
            fn = raw.get("function") or {}
            args = fn.get("arguments") or {}
            if isinstance(args, str):  # OpenAI format: a JSON string
                try:
                    args = json.loads(args) if args.strip() else {}
                except ValueError:
                    args = {}
            calls.append(ToolCall(id=raw.get("id") or uuid.uuid4().hex[:8], name=fn.get("name", ""), arguments=args))
        text = THINK_RE.sub("", message.get("content") or "").strip()
        return LlmTurn(text=text, tool_calls=calls)

    def add_tool_results(self, results: list[ToolResult]) -> None:
        for r in results:
            self.messages.append({"role": "tool", "tool_call_id": r.call.id, "content": r.content})

    def add_user_note(self, text: str) -> None:
        self.messages.append({"role": "user", "content": text})


def make_provider(settings: Settings) -> LlmProvider:
    if settings.llm_provider == "anthropic":
        return AnthropicProvider(settings.anthropic_model, settings.anthropic_effort, settings.llm_call_timeout_s)
    if settings.llm_provider == "ollama":
        return OllamaProvider(settings.ollama_base_url, settings.ollama_model, settings.ollama_num_ctx,
                              settings.llm_call_timeout_s, think=settings.ollama_think)
    if settings.llm_provider == "groq":
        return GroqProvider(settings.groq_api_key, settings.groq_model, settings.groq_base_url,
                            settings.groq_max_tokens, min(settings.llm_call_timeout_s, 60.0))
    raise ValueError(f"Unknown LLM_PROVIDER {settings.llm_provider!r} (use 'ollama', 'anthropic' or 'groq')")
