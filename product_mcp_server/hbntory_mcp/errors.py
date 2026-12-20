"""One error shape for every tool:

    {"error": {"code": "...", "message": "...", "retryable": true|false}}

returned as an MCP tool result with isError=true. Messages are written for the AI agent: they
say what is unavailable and that it must not guess.
"""

from __future__ import annotations

import json
from enum import StrEnum

from mcp_types import CallToolResult, TextContent


class ErrorCode(StrEnum):
    PRODUCT_NOT_FOUND = "product_not_found"
    PRODUCT_API_UNAVAILABLE = "product_api_unavailable"
    PRODUCT_API_TIMEOUT = "product_api_timeout"
    INVALID_INPUT = "invalid_input"
    DATABASE_UNAVAILABLE = "database_unavailable"
    BRANCH_NOT_FOUND = "branch_not_found"


RETRYABLE = {
    ErrorCode.PRODUCT_NOT_FOUND: False,
    ErrorCode.PRODUCT_API_UNAVAILABLE: True,
    ErrorCode.PRODUCT_API_TIMEOUT: True,
    ErrorCode.INVALID_INPUT: False,
    ErrorCode.DATABASE_UNAVAILABLE: True,
    ErrorCode.BRANCH_NOT_FOUND: False,
}

DO_NOT_GUESS = "Tell the customer this information is not available right now; do not guess or invent it."


class ToolFailure(Exception):
    """Raised inside tool implementations; turned into the error shape at the MCP boundary."""

    def __init__(self, code: ErrorCode, message: str):
        super().__init__(message)
        self.code = code
        self.message = message

    @property
    def retryable(self) -> bool:
        return RETRYABLE[self.code]

    def payload(self) -> dict:
        return {"error": {"code": self.code.value, "message": self.message, "retryable": self.retryable}}

    def to_result(self) -> CallToolResult:
        payload = self.payload()
        return CallToolResult(
            content=[TextContent(type="text", text=json.dumps(payload, ensure_ascii=False))],
            structured_content=payload,
            is_error=True,
        )


def product_not_found(sku: str) -> ToolFailure:
    return ToolFailure(
        ErrorCode.PRODUCT_NOT_FOUND,
        f"No product with SKU '{sku}' exists in the catalog. Tell the customer it was not found; "
        "use search_products to look for similar names.",
    )


def api_unavailable(detail: str) -> ToolFailure:
    return ToolFailure(
        ErrorCode.PRODUCT_API_UNAVAILABLE,
        f"The product catalog is unavailable ({detail}). {DO_NOT_GUESS}",
    )


def api_timeout(seconds: float) -> ToolFailure:
    return ToolFailure(
        ErrorCode.PRODUCT_API_TIMEOUT,
        f"The product catalog did not answer within {seconds:g} s. {DO_NOT_GUESS}",
    )


def database_unavailable() -> ToolFailure:
    return ToolFailure(
        ErrorCode.DATABASE_UNAVAILABLE,
        f"Stock data cannot be read right now (database unavailable). {DO_NOT_GUESS}",
    )


def invalid_input(message: str) -> ToolFailure:
    return ToolFailure(ErrorCode.INVALID_INPUT, message)
