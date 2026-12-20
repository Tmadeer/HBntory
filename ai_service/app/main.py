"""FastAPI app: POST /api/ask, GET /health.

Run locally:  uvicorn app.main:app --port 8001
"""

from __future__ import annotations

import logging
import time
from contextlib import asynccontextmanager
from typing import Any

import anyio
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .agent import Agent, is_arabic
from .config import Settings
from .errors import LlmTimeout, ServiceFailure
from .llm import LlmProvider, make_provider
from .mcp_tools import connect_mcp

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger("ai_service")

INVALID_EMPTY = ("السؤال مطلوب.", "A question is required.")
INVALID_LONG = ("السؤال طويل جداً (الحد {n} حرفاً).", "The question is too long (max {n} characters).")
INVALID_BODY = ('أرسل JSON بالشكل {"question": "..."}.', 'Send JSON like {"question": "..."}.')


def _error(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(status_code=status, content={"answer": message, "error": {"code": code, "message": message}})


def create_app(settings: Settings | None = None, provider: LlmProvider | None = None, mcp_connector=None) -> FastAPI:
    settings = settings or Settings.from_env()
    provider = provider or make_provider(settings)
    connector = mcp_connector or (lambda: connect_mcp(settings.mcp_server_url))
    agent = Agent(provider, settings.max_tool_calls)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        log.info("ai_service ready provider=%s model=%s mcp=%s debug=%s", provider.name,
                 getattr(provider, "model", "?"), settings.mcp_server_url, settings.debug)
        yield

    app = FastAPI(title="HBntory AI Query Service", version="1.0.0", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Content-Type"],
        allow_credentials=False,
    )

    @app.get("/health")
    async def health(deep: bool = False) -> dict[str, Any]:
        body: dict[str, Any] = {"status": "ok", "service": "ai-service", "provider": provider.name}
        if deep:
            checks = {}
            try:
                await provider.check()
                checks["llm"] = "ok"
            except ServiceFailure as exc:
                checks["llm"] = exc.code
            try:
                async with connector() as toolbox:
                    checks["mcp"] = f"ok ({len(toolbox.specs)} tools)"
            except ServiceFailure as exc:
                checks["mcp"] = exc.code
            body["checks"] = checks
        return body

    @app.post("/api/ask")
    async def ask(request: Request) -> JSONResponse:
        try:
            payload = await request.json()
        except ValueError:
            payload = None
        question = payload.get("question") if isinstance(payload, dict) else None
        if not isinstance(question, str):
            return _error(400, "invalid_request", " / ".join(INVALID_BODY))
        question = question.strip()
        arabic = is_arabic(question)
        if not question:
            return _error(400, "empty_question", " / ".join(INVALID_EMPTY))
        if len(question) > settings.max_question_chars:
            ar, en = INVALID_LONG
            n = settings.max_question_chars
            return _error(400, "question_too_long", (ar if arabic else en).format(n=n))

        started = time.perf_counter()
        try:
            with anyio.fail_after(settings.request_timeout_s):
                async with connector() as toolbox:
                    result = await agent.answer(question, toolbox)
        except TimeoutError:
            failure: ServiceFailure = LlmTimeout("whole request timeout")
            log.warning("ask failed code=%s chars=%d", failure.code, len(question))
            return _error(failure.status, failure.code, failure.message_ar if arabic else failure.message_en)
        except ServiceFailure as failure:
            log.warning("ask failed code=%s detail=%s chars=%d", failure.code, failure.detail, len(question))
            return _error(failure.status, failure.code, failure.message_ar if arabic else failure.message_en)

        elapsed = int((time.perf_counter() - started) * 1000)
        log.info("ask done status=%s tools=%d duration_ms=%d chars=%d",
                 result.status, len(result.tool_calls), elapsed, len(question))
        body: dict[str, Any] = {"answer": result.answer, "status": result.status}
        if settings.debug:
            body["tool_calls"] = [r.public() for r in result.tool_calls]
            body["duration_ms"] = elapsed
        return JSONResponse(body)

    return app


app = create_app()  # uvicorn app.main:app
