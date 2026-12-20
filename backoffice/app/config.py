"""Application configuration, read from environment variables (backoffice/.env in development)."""

import os
from datetime import timedelta
from pathlib import Path

from dotenv import load_dotenv

# backoffice/.env, whatever the current directory is. Real environment variables win.
load_dotenv(Path(__file__).resolve().parents[1] / ".env")


def _float_env(name: str, default: float) -> float:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    return float(raw)


def _bool_env(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


class Config:
    # Required: signs the session cookie and CSRF tokens. create_app() refuses to start without it.
    SECRET_KEY = os.environ.get("SECRET_KEY")

    SQLALCHEMY_DATABASE_URI = os.environ.get("DATABASE_URL", "sqlite:///hbntory_dev.db")
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # --- Session cookie (docs/AUTH.md) ---
    SESSION_COOKIE_NAME = "hbntory_session"
    SESSION_COOKIE_HTTPONLY = True          # not readable from JavaScript
    SESSION_COOKIE_SAMESITE = "Lax"         # not sent on cross-site POSTs
    # No SSL in this project (allowed by the requirements). Set to true behind HTTPS.
    SESSION_COOKIE_SECURE = _bool_env("SESSION_COOKIE_SECURE", False)
    PERMANENT_SESSION_LIFETIME = timedelta(hours=8)
    SESSION_REFRESH_EACH_REQUEST = True
    # No "remember me": the session ends with the browser or after 8 hours.
    REMEMBER_COOKIE_HTTPONLY = True
    REMEMBER_COOKIE_SAMESITE = "Lax"

    # --- CSRF (Flask-WTF), on for every POST form ---
    WTF_CSRF_ENABLED = True
    WTF_CSRF_TIME_LIMIT = 8 * 3600

    PRODUCT_API_URL = os.environ.get("PRODUCT_API_URL", "http://localhost:5001")
    PRODUCT_API_CONNECT_TIMEOUT_S = _float_env("PRODUCT_API_CONNECT_TIMEOUT_S", 2.0)
    # The Product API can simulate delays of up to 3000 ms: keep the read timeout above that.
    PRODUCT_API_READ_TIMEOUT_S = _float_env("PRODUCT_API_READ_TIMEOUT_S", 5.0)
    PRODUCT_API_RETRIES = 1


class TestConfig(Config):
    TESTING = True
    SECRET_KEY = "test-only-not-a-secret"
    SQLALCHEMY_DATABASE_URI = "sqlite://"
    PRODUCT_API_URL = "http://products.test"
