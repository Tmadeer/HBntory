"""Integration fixtures: the real PostgreSQL and Product API from docker-compose.

Everything here is skipped automatically when the stack is not reachable (Docker stopped,
`docker compose up` not run, or no root .env). Nothing touches the development database:
a throw-away database `hbntory_test` is created, migrated with Alembic, and dropped at the end.

Settings come from the root .env (the one docker compose uses); environment variables
override them. Optional overrides: DB_HOST (default localhost), INTEGRATION_PRODUCT_API_URL.
"""

from __future__ import annotations

import os
from pathlib import Path

import httpx
import pytest
from dotenv import dotenv_values

BACKOFFICE_DIR = Path(__file__).resolve().parents[2]
PROJECT_ROOT = BACKOFFICE_DIR.parent
TEST_DB_NAME = "hbntory_test"

REQUIRED_KEYS = ("POSTGRES_DB", "POSTGRES_USER", "POSTGRES_PASSWORD", "DB_READONLY_USER", "DB_READONLY_PASSWORD")


def _settings() -> dict[str, str]:
    values = {k: v for k, v in dotenv_values(PROJECT_ROOT / ".env").items() if v is not None}
    for key in (*REQUIRED_KEYS, "DB_HOST", "DB_HOST_PORT", "PRODUCTS_API_HOST_PORT", "INTEGRATION_PRODUCT_API_URL"):
        if os.environ.get(key):
            values[key] = os.environ[key]
    return values


@pytest.fixture(scope="session")
def settings() -> dict[str, str]:
    values = _settings()
    missing = [k for k in REQUIRED_KEYS if not values.get(k)]
    if missing:
        pytest.skip(f"Integration settings missing ({', '.join(missing)}): create the root .env")
    values.setdefault("DB_HOST", "localhost")
    values.setdefault("DB_HOST_PORT", "5432")
    values.setdefault(
        "INTEGRATION_PRODUCT_API_URL",
        f"http://localhost:{values.get('PRODUCTS_API_HOST_PORT', '5001')}",
    )
    return values


def conninfo(settings: dict[str, str], user_key: str, password_key: str, dbname: str) -> str:
    import psycopg.conninfo

    return psycopg.conninfo.make_conninfo(
        host=settings["DB_HOST"],
        port=settings["DB_HOST_PORT"],
        dbname=dbname,
        user=settings[user_key],
        password=settings[password_key],
        connect_timeout=3,
    )


@pytest.fixture(scope="session")
def product_api_url(settings) -> str:
    url = settings["INTEGRATION_PRODUCT_API_URL"].rstrip("/")
    try:
        response = httpx.get(f"{url}/health", timeout=3)
    except httpx.HTTPError as exc:
        pytest.skip(f"Product API not reachable at {url} ({type(exc).__name__}): run `docker compose up -d`")
    if response.status_code != 200:
        pytest.skip(f"Product API at {url} is not healthy (HTTP {response.status_code})")
    return url


@pytest.fixture(scope="session")
def test_database(settings):
    """Create hbntory_test, yield its owner conninfo, drop it afterwards."""
    import psycopg
    from psycopg import sql

    admin_info = conninfo(settings, "POSTGRES_USER", "POSTGRES_PASSWORD", settings["POSTGRES_DB"])
    try:
        admin = psycopg.connect(admin_info, autocommit=True)
    except psycopg.OperationalError as exc:
        pytest.skip(f"PostgreSQL not reachable ({exc.__class__.__name__}): run `docker compose up -d`")

    name = sql.Identifier(TEST_DB_NAME)
    with admin:
        admin.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(name))
        admin.execute(sql.SQL("CREATE DATABASE {}").format(name))
        admin.execute(
            sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(
                name, sql.Identifier(settings["DB_READONLY_USER"])
            )
        )
    try:
        yield conninfo(settings, "POSTGRES_USER", "POSTGRES_PASSWORD", TEST_DB_NAME)
    finally:
        with psycopg.connect(admin_info, autocommit=True) as admin:
            admin.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(name))


@pytest.fixture(scope="session")
def pg_app(settings, test_database, product_api_url):
    """Backoffice app on hbntory_test, schema created by the real Alembic migrations."""
    from flask_migrate import upgrade
    from sqlalchemy.engine import URL

    from app import create_app
    from app.config import Config
    from app.extensions import db

    class IntegrationConfig(Config):
        TESTING = True
        SECRET_KEY = "integration-test-only"
        SQLALCHEMY_DATABASE_URI = URL.create(
            "postgresql+psycopg",
            username=settings["POSTGRES_USER"],
            password=settings["POSTGRES_PASSWORD"],
            host=settings["DB_HOST"],
            port=int(settings["DB_HOST_PORT"]),
            database=TEST_DB_NAME,
        ).render_as_string(hide_password=False)
        PRODUCT_API_URL = product_api_url

    previous = os.environ.get("DB_READONLY_USER")
    os.environ["DB_READONLY_USER"] = settings["DB_READONLY_USER"]  # read by migration 0002
    app = create_app(IntegrationConfig)
    try:
        with app.app_context():
            upgrade(directory=str(BACKOFFICE_DIR / "migrations"))
            yield app
            db.session.remove()
            db.engine.dispose()
    finally:
        if previous is None:
            os.environ.pop("DB_READONLY_USER", None)
        else:
            os.environ["DB_READONLY_USER"] = previous


@pytest.fixture
def pg_session(pg_app):
    """Clean tables before each test."""
    from sqlalchemy import text

    from app.extensions import db

    db.session.execute(text("TRUNCATE stock, users, branches RESTART IDENTITY CASCADE"))
    db.session.commit()
    yield db.session
    db.session.rollback()


@pytest.fixture
def readonly_conninfo(settings, test_database) -> str:
    return conninfo(settings, "DB_READONLY_USER", "DB_READONLY_PASSWORD", TEST_DB_NAME)
