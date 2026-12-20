"""Settings from environment variables (docker-compose) or the project's .env files (local run)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

SERVICE_DIR = Path(__file__).resolve().parents[1]
PROJECT_ROOT = SERVICE_DIR.parent


def _env(name: str, default: str) -> str:
    value = os.environ.get(name)
    return value if value not in (None, "") else default


def _bool(name: str, default: bool) -> bool:
    return _env(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    llm_provider: str = "ollama"                      # ollama | anthropic | groq
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "qwen3:8b"
    ollama_num_ctx: int = 8192
    ollama_think: bool | None = None                  # qwen3: False = fast answers without "thinking"
    anthropic_model: str = "claude-haiku-5-5"
    anthropic_effort: str = "medium"
    groq_api_key: str = field(default="", repr=False)  # never logged or printed
    groq_model: str = "qwen/qwen3.8-27b"
    groq_base_url: str = "https://api.groq.com/openai/v1"
    groq_max_tokens: int = 700                        # below the free tier's output tokens per minute
    mcp_server_url: str = "http://localhost:8002/mcp"
    max_tool_calls: int = 8
    request_timeout_s: float = 240.0                  # whole question; local CPU models are slow
    llm_call_timeout_s: float = 180.0                 # one model call
    max_question_chars: int = 500
    debug: bool = False                               # adds tool_calls to responses
    cors_origins: list[str] = field(default_factory=lambda: ["http://localhost:8080"])

    @classmethod
    def from_env(cls) -> Settings:
        load_dotenv(SERVICE_DIR / ".env", override=False)
        load_dotenv(PROJECT_ROOT / ".env", override=False)
        return cls(
            llm_provider=_env("LLM_PROVIDER", "ollama").strip().lower(),
            ollama_base_url=_env("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/"),
            ollama_model=_env("OLLAMA_MODEL", "qwen3:8b"),
            ollama_num_ctx=int(_env("OLLAMA_NUM_CTX", "8192")),
            ollama_think=None if _env("OLLAMA_THINK", "") == "" else _bool("OLLAMA_THINK", False),
            anthropic_model=_env("ANTHROPIC_MODEL", "claude-haiku-5-5"),
            anthropic_effort=_env("ANTHROPIC_EFFORT", "medium"),
            groq_api_key=_env("GROQ_API_KEY", ""),
            groq_model=_env("GROQ_MODEL", "qwen/qwen3.8-27b"),
            groq_base_url=_env("GROQ_BASE_URL", "https://api.groq.com/openai/v1").rstrip("/"),
            groq_max_tokens=int(_env("GROQ_MAX_TOKENS", "700")),
            mcp_server_url=_env("MCP_SERVER_URL", "http://localhost:8002/mcp"),
            max_tool_calls=int(_env("AGENT_MAX_TOOL_CALLS", "8")),
            request_timeout_s=float(_env("AGENT_TIMEOUT_S", "240")),
            llm_call_timeout_s=float(_env("LLM_CALL_TIMEOUT_S", "180")),
            max_question_chars=int(_env("MAX_QUESTION_CHARS", "500")),
            debug=_bool("AI_DEBUG", False),
            cors_origins=[o.strip() for o in _env("CORS_ALLOWED_ORIGINS", "http://localhost:8080").split(",") if o.strip()],
        )
