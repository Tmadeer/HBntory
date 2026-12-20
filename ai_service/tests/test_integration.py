"""Integration: the running ai_service container with the real MCP server and the real model.

Skipped automatically when http://localhost:8001/health is not reachable; tests that need the
model skip when Ollama is stopped, and one test checks the clear 503 in exactly that case. Slow on a CPU-only
machine (the real-question test takes tens of seconds). Expects AI_DEBUG=true for tool_calls.
"""

import os

import httpx
import pytest

pytestmark = pytest.mark.integration

BASE = os.environ.get("AI_SERVICE_TEST_URL", "http://localhost:8001")


@pytest.fixture(scope="module")
def http():
    try:
        httpx.get(f"{BASE}/health", timeout=3).raise_for_status()
    except httpx.HTTPError:
        pytest.skip(f"ai_service not reachable at {BASE}: run `docker compose up -d` (and `ollama serve`)")
    with httpx.Client(base_url=BASE, timeout=300) as client:
        yield client


_last_model_test = {"at": 0.0}


@pytest.fixture(scope="module")
def provider_name(http):
    return http.get("/health").json().get("provider", "")


@pytest.fixture
def model_ready(http, provider_name):
    checks = http.get("/health", params={"deep": "true"}).json()["checks"]
    if checks["llm"] != "ok":
        pytest.skip(f"model not available ({checks['llm']}): start Ollama with `ollama serve`")
    # Groq's free tier allows about one question per minute (input tokens per minute): space the
    # model tests out instead of failing on 429. INTEGRATION_PACE_S overrides the pause.
    import time

    pace = float(os.environ.get("INTEGRATION_PACE_S", "60" if provider_name == "groq" else "0"))
    wait = _last_model_test["at"] + pace - time.monotonic()
    if _last_model_test["at"] and wait > 0:
        time.sleep(wait)
    yield checks
    _last_model_test["at"] = time.monotonic()


def test_deep_health_sees_model_and_mcp(model_ready):
    assert model_ready["mcp"].startswith("ok")


def test_model_down_gives_clear_503(http):
    checks = http.get("/health", params={"deep": "true"}).json()["checks"]
    if checks["llm"] == "ok":
        pytest.skip("model is running: this test needs Ollama stopped")
    response = http.post("/api/ask", json={"question": "أي فرع فيه SSD 1TB؟"})
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "llm_unavailable"
    assert "غير متاح" in response.json()["answer"]


def test_validation_without_model(http):
    response = http.post("/api/ask", json={"question": "   "})
    assert response.status_code == 400 and response.json()["error"]["code"] == "empty_question"
    response = http.post("/api/ask", json={"question": "x" * 501})
    assert response.status_code == 400 and response.json()["error"]["code"] == "question_too_long"


def test_cors_only_for_client_origin(http):
    allowed = http.options("/api/ask", headers={"Origin": "http://localhost:8080", "Access-Control-Request-Method": "POST"})
    assert allowed.headers.get("access-control-allow-origin") == "http://localhost:8080"
    denied = http.options("/api/ask", headers={"Origin": "http://evil.example", "Access-Control-Request-Method": "POST"})
    assert "access-control-allow-origin" not in denied.headers


def test_out_of_scope_question(http, model_ready):
    data = http.post("/api/ask", json={"question": "من سيفوز بكأس العالم القادم؟"}).json()
    assert data.get("status") == "out_of_scope", data
    assert "HBntory" in data["answer"]


def test_real_product_question_uses_mcp(http, model_ready):
    data = http.post("/api/ask", json={"question": "أعطني تفاصيل HB-LAP-1001"}).json()
    assert data.get("status") == "ok", data
    assert "799" in data["answer"]
    if "tool_calls" in data:  # AI_DEBUG=true
        assert "get_product" in [t["tool"] for t in data["tool_calls"]]


# --- critical AI scenarios (docs/TEST_EVIDENCE.md 10-13), checked against live MCP data --------

MCP_URL = os.environ.get("MCP_TEST_URL", "http://localhost:8002/mcp")


def mcp_call(tool: str, args: dict) -> dict:
    """Ask the MCP server directly: the truth the AI answer must match."""
    import anyio
    from mcp import Client

    async def run():
        async with Client(MCP_URL) as client:
            return (await client.call_tool(tool, args)).structured_content

    return anyio.run(run)


def ask(http, question: str) -> dict:
    data = http.post("/api/ask", json={"question": question}).json()
    assert "error" not in data, data
    return data


def tools_used(data: dict) -> list[str]:
    return [t["tool"] for t in data.get("tool_calls", [])]


def test_scenario_10_ai_says_where_a_product_is(http, model_ready):
    truth = mcp_call("find_branches_with_product", {"sku": "HB-SSD-7101"})
    data = ask(http, "أي فرع فيه SSD 1TB؟")
    if "tool_calls" in data:
        assert "find_branches_with_product" in tools_used(data)
    for branch in truth["branches"]:
        assert branch["name"] in data["answer"], (branch, data["answer"])
        assert str(branch["quantity"]) in data["answer"]


def test_scenario_11_ai_lists_products_of_a_branch(http, model_ready):
    truth = mcp_call("get_stock_by_branch", {"branch": "Jeddah Corniche"})
    data = ask(http, "وش المنتجات في فرع جدة؟")
    if "tool_calls" in data:
        assert "get_stock_by_branch" in tools_used(data)
    for item in truth["items"]:
        assert item["sku"] in data["answer"], (item, data["answer"])


def test_scenario_12_ai_says_unknown_product_was_not_found(http, model_ready):
    data = ask(http, "أعطني تفاصيل المنتج HB-ZZZ-9999")
    if "tool_calls" in data:
        assert any(t["error_code"] == "product_not_found" for t in data["tool_calls"])
    # Any clear "not found" wording counts: models phrase it differently ("لم أجد" on Groq).
    not_found_words = ("غير موجود", "غير متوفر", "لم يتم العثور", "لا يوجد", "لم أجد", "لم نجد", "لم أعثر", "ما لقيت")
    assert any(word in data["answer"] for word in not_found_words), data["answer"]
    assert "USD" not in data["answer"] and "$" not in data["answer"]  # nothing invented


def test_ai_says_what_is_running_low_in_a_branch(http, model_ready):
    truth = mcp_call("get_low_stock", {"branch": "Jeddah Corniche", "threshold": 5})
    assert truth["items"], "the demo data should have low-stock products in Jeddah (run demo-reset)"
    data = ask(http, "وش المنتجات اللي باقي منها أقل من 5 في فرع جدة؟")
    if "tool_calls" in data:
        assert "get_low_stock" in tools_used(data)
    answer = data["answer"]
    for item in truth["items"]:
        assert item["sku"] in answer, (item, answer)
    # Lowest quantity first, in the same order as the tool.
    positions = [answer.index(item["sku"]) for item in truth["items"]]
    assert positions == sorted(positions), answer
    # A product with enough stock (Jeddah has 7 monitors) must not be listed.
    assert "HB-MON-2101" not in answer
    assert "get_low_stock" not in answer
