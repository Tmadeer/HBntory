"""Client page checks.

- static (always): the files follow the rules (RTL, 500-char limit, no innerHTML, one config).
- integration (skipped if http://localhost:8080 is down): nginx serves the page and config.js.
Run: python -m pytest client_web/tests   (stdlib + pytest only)
"""

import os
import re
import urllib.error
import urllib.request
from pathlib import Path

import pytest

STATIC = Path(__file__).resolve().parents[1] / "static"
BASE = os.environ.get("CLIENT_WEB_TEST_URL", "http://localhost:8080")


def read(name: str) -> str:
    return (STATIC / name).read_text(encoding="utf-8")


# --- static -------------------------------------------------------------------------------


def test_page_is_arabic_rtl_with_limits():
    html = read("index.html")
    assert '<html lang="ar" dir="rtl">' in html
    assert 'maxlength="500"' in html
    assert 'src="config.js"' in html and 'src="app.js"' in html
    assert html.index('src="config.js"') < html.index('src="app.js"')  # config loads first
    assert len(re.findall(r'class="example"', html)) == 5


def test_answers_are_never_inserted_as_html():
    js = read("app.js")
    assert "innerHTML" not in js and "outerHTML" not in js and "insertAdjacentHTML" not in js
    assert "textContent" in js


def test_service_url_lives_only_in_config_js():
    assert "http://localhost:8001/api/ask" in read("config.js")
    for name in ("app.js", "index.html", "styles.css"):
        assert "8001" not in read(name), name


def test_answer_text_keeps_new_lines():
    assert re.search(r"\.text\s*\{[^}]*white-space:\s*pre-wrap", read("styles.css"))


def test_each_question_is_sent_alone():
    js = read("app.js")
    assert "JSON.stringify({ question })" in js
    assert "AbortController" in js and "timeoutSeconds" in js


# --- served by nginx ----------------------------------------------------------------------


def fetch(path: str):
    with urllib.request.urlopen(BASE + path, timeout=5) as response:
        return response.status, dict(response.headers), response.read().decode("utf-8")


@pytest.fixture(scope="module")
def served():
    try:
        fetch("/health")
    except (urllib.error.URLError, OSError):
        pytest.skip(f"client_web not reachable at {BASE}: run `docker compose up -d client_web`")
    return True


@pytest.mark.integration
def test_nginx_serves_the_page(served):
    status, headers, body = fetch("/")
    assert status == 200
    assert headers["Content-Type"].startswith("text/html")
    assert 'dir="rtl"' in body and "اسأل" in body
    assert "connect-src 'self' http://localhost:8001" in headers["Content-Security-Policy"]
    assert headers["X-Content-Type-Options"] == "nosniff"


@pytest.mark.integration
def test_nginx_serves_config_js_uncached(served):
    status, headers, body = fetch("/config.js")
    assert status == 200
    assert "apiUrl" in body and "http://localhost:8001/api/ask" in body
    assert "no-cache" in headers.get("Cache-Control", "")


@pytest.mark.integration
def test_static_assets_and_health(served):
    for path in ("/app.js", "/styles.css"):
        assert fetch(path)[0] == 200
    assert fetch("/health")[2].strip() == "ok"
