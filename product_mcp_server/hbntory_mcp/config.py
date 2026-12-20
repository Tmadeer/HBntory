"""Settings from environment variables (docker-compose) or the project's .env files (local run)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy.engine import URL

PACKAGE_DIR = Path(__file__).resolve().parent
SERVICE_DIR = PACKAGE_DIR.parent
PROJECT_ROOT = SERVICE_DIR.parent


def _load_env_files() -> None:
    # Real environment variables always win; then product_mcp_server/.env; then the root .env.
    load_dotenv(SERVICE_DIR / ".env", override=False)
    load_dotenv(PROJECT_ROOT / ".env", override=False)


def _env(name: str, default: str | None = None) -> str | None:
    value = os.environ.get(name)
    return value if value not in (None, "") else default


@dataclass(frozen=True)
class Settings:
    product_api_url: str
    database_url: str
    api_connect_timeout: float = 2.0
    # The Product API can delay answers by up to 3000 ms: the read timeout must be above that.
    api_read_timeout: float = 5.0
    api_retries: int = 1
    db_connect_timeout: int = 3
    host: str = "127.0.0.1"
    port: int = 8002
    path: str = "/mcp"
    allowed_hosts: list[str] = field(default_factory=lambda: ["127.0.0.1:*", "localhost:*"])

    @classmethod
    def from_env(cls) -> Settings:
        _load_env_files()
        database_url = _env("READONLY_DATABASE_URL") or URL.create(
            "postgresql+psycopg",
            username=_env("DB_READONLY_USER", "hbntory_readonly"),
            password=_env("DB_READONLY_PASSWORD", ""),
            host=_env("DB_HOST", "localhost"),
            port=int(_env("DB_PORT") or _env("DB_HOST_PORT") or "5432"),
            database=_env("POSTGRES_DB", "hbntory"),
        ).render_as_string(hide_password=False)
        api_port = _env("PRODUCTS_API_HOST_PORT", "5001")
        allowed = _env("MCP_ALLOWED_HOSTS", "127.0.0.1:*,localhost:*")
        return cls(
            product_api_url=_env("PRODUCT_API_URL", f"http://localhost:{api_port}"),
            database_url=database_url,
            api_connect_timeout=float(_env("PRODUCT_API_CONNECT_TIMEOUT_S", "2")),
            api_read_timeout=float(_env("PRODUCT_API_READ_TIMEOUT_S", "5")),
            host=_env("MCP_HOST", "127.0.0.1"),
            port=int(_env("MCP_PORT", "8002")),
            allowed_hosts=[h.strip() for h in allowed.split(",") if h.strip()],
        )
