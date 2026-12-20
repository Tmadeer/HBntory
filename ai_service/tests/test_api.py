"""POST /api/ask and GET /health with a fake LLM and a fake MCP toolbox."""

import logging

import pytest

from app.agent import NOT_VERIFIED_AR, OUT_OF_SCOPE_AR, OUT_OF_SCOPE_EN
from app.errors import LlmTimeout, LlmUnavailable
from app.llm import LlmTurn
from tests.conftest import FakeToolbox, call, make_client, two_step


def ask(client, question, **kwargs):
    return client.post("/api/ask", json={"question": question}, **kwargs)


# --- input validation ---------------------------------------------------------------------


@pytest.mark.parametrize("body", [{"question": ""}, {"question": "   \n "}])
def test_empty_question_is_refused(body):
    client, provider, _ = make_client(two_step([], "x"))
    response = client.post("/api/ask", json=body)
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "empty_question"
    assert provider.turns_served == 0


def test_too_long_question_is_refused():
    client, provider, _ = make_client(two_step([], "x"))
    response = ask(client, "س" * 501)
    assert response.status_code == 400
    data = response.json()
    assert data["error"]["code"] == "question_too_long" and "500" in data["answer"]
    assert provider.turns_served == 0


def test_500_chars_is_accepted():
    client, _, _ = make_client(two_step([call("get_product", sku="HB-LAP-1001")], "ok"))
    assert ask(client, "a" * 500).status_code == 200


@pytest.mark.parametrize("payload", [{"q": "hi"}, {"question": 5}, ["question"]])
def test_malformed_body_is_refused(payload):
    client, _, _ = make_client(two_step([], "x"))
    response = client.post("/api/ask", json=payload)
    assert response.status_code == 400 and response.json()["error"]["code"] == "invalid_request"


def test_non_json_body_is_refused():
    client, _, _ = make_client(two_step([], "x"))
    response = client.post("/api/ask", content=b"not json", headers={"Content-Type": "application/json"})
    assert response.status_code == 400


# --- normal answer + tool-call visibility ---------------------------------------------------


def test_answer_with_tool_calls_in_debug():
    client, _, toolbox = make_client(two_step([call("get_product", sku="HB-LAP-1001")],
                                              "Holberton Student Laptop 14 costs 799 USD."))
    response = ask(client, "details of HB-LAP-1001")
    assert response.status_code == 200
    data = response.json()
    assert data["answer"] == "Holberton Student Laptop 14 costs 799 USD."
    assert data["status"] == "ok"
    assert data["tool_calls"] == [{"tool": "get_product", "arguments": {"sku": "HB-LAP-1001"}, "ok": True,
                                   "duration_ms": data["tool_calls"][0]["duration_ms"], "error_code": None}]
    assert toolbox.calls == [("get_product", {"sku": "HB-LAP-1001"})]


def test_tool_calls_hidden_without_debug():
    client, _, _ = make_client(two_step([call("get_product", sku="HB-LAP-1001")], "ok"), debug=False)
    data = ask(client, "details of HB-LAP-1001").json()
    assert "tool_calls" not in data and "duration_ms" not in data


def test_every_tool_call_is_logged_without_the_question(caplog):
    caplog.set_level(logging.INFO, logger="ai_service")
    client, _, _ = make_client(two_step(
        [call("search_products", query="ssd"), call("find_branches_with_product", sku="HB-SSD-7101")], "Dammam."))
    ask(client, "secret-customer-text which branch has the ssd")
    lines = [r.getMessage() for r in caplog.records if r.name == "ai_service.tools"]
    assert len(lines) == 2
    assert lines[0].startswith("tool_call tool=search_products args={\"query\":\"ssd\"} duration_ms=")
    assert "ok=true" in lines[1] and "find_branches_with_product" in lines[1]
    assert all("secret-customer-text" not in r.getMessage() for r in caplog.records)


# --- out of scope -------------------------------------------------------------------------


@pytest.mark.parametrize("question, expected", [("من سيفوز في الانتخابات؟", OUT_OF_SCOPE_AR),
                                                ("Write me a Python sort function", OUT_OF_SCOPE_EN)])
def test_out_of_scope_gets_fixed_reply(question, expected):
    client, _, toolbox = make_client(lambda s: LlmTurn(text="OUT_OF_SCOPE"))
    data = ask(client, question).json()
    assert data["answer"] == expected and data["status"] == "out_of_scope"
    assert toolbox.calls == []


# --- grounding ------------------------------------------------------------------------------


def test_answer_without_tools_is_challenged_then_refused():
    client, provider, _ = make_client(lambda s: LlmTurn(text="The laptop costs 500 USD."))  # invented
    data = ask(client, "كم سعر اللابتوب؟").json()
    assert data["answer"] == NOT_VERIFIED_AR and data["status"] == "not_verified"
    assert provider.sessions[0].notes  # the model was asked to use the tools first
    assert "500" not in data["answer"]


def test_model_uses_tools_after_the_nudge():
    def script(session):
        if not session.notes:
            return LlmTurn(text="I think it is 500.")
        if not session.tool_results:
            return LlmTurn(text="", tool_calls=[call("get_product", sku="HB-LAP-1001")])
        return LlmTurn(text="799 USD.")

    client, _, _ = make_client(script)
    assert ask(client, "price of HB-LAP-1001").json()["answer"] == "799 USD."


def test_tool_error_reaches_the_model_and_answer_says_unavailable():
    def script(session):
        if not session.tool_results:
            return LlmTurn(text="", tool_calls=[call("get_product", sku="HB-LAP-1001")])
        result = session.tool_results[0]
        assert result.is_error and "product_api_unavailable" in result.content
        return LlmTurn(text="Sorry, product information is not available right now.")

    client, _, _ = make_client(script, toolbox=FakeToolbox(errors={"get_product": "product_api_unavailable"}))
    data = ask(client, "details of HB-LAP-1001").json()
    assert data["status"] == "partial"
    assert "not available" in data["answer"]
    assert data["tool_calls"][0]["ok"] is False and data["tool_calls"][0]["error_code"] == "product_api_unavailable"


def test_internal_names_are_scrubbed_from_answer():
    client, _, _ = make_client(two_step([call("get_product", sku="HB-LAP-1001")],
                                        "I called get_product and got product_api_unavailable."))
    answer = ask(client, "details of HB-LAP-1001").json()["answer"]
    assert "get_product" not in answer and "product_api_unavailable" not in answer


def test_tool_call_limit():
    def script(session):  # a model that never stops calling tools
        return LlmTurn(text="Done with what I have.", tool_calls=[call("list_branches")])

    client, _, toolbox = make_client(script, max_tool_calls=3)
    data = ask(client, "what branches are there").json()
    assert len(toolbox.calls) == 3
    assert data["status"] == "partial" and data["answer"] == "Done with what I have."


# --- dependencies down ----------------------------------------------------------------------


def test_mcp_down_gives_clear_503():
    client, provider, _ = make_client(two_step([], "x"), mcp_down=True)
    response = ask(client, "أي فرع فيه SSD؟")
    assert response.status_code == 503
    data = response.json()
    assert data["error"]["code"] == "data_unavailable" and "غير متاحة" in data["answer"]
    assert provider.turns_served == 0


@pytest.mark.parametrize("question, word", [("وش في فرع جدة؟", "نموذج الذكاء الاصطناعي غير متاح"),
                                            ("what is in Jeddah?", "AI model is not available")])
def test_llm_down_gives_clear_503(question, word):
    client, _, _ = make_client(lambda s: LlmUnavailable("ollama not reachable"))
    response = ask(client, question)
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "llm_unavailable" and word in response.json()["answer"]


def test_llm_timeout_gives_504():
    client, _, _ = make_client(lambda s: LlmTimeout("slow"))
    response = ask(client, "details of HB-LAP-1001")
    assert response.status_code == 504 and response.json()["error"]["code"] == "llm_timeout"


def test_whole_request_timeout():
    import anyio

    async def slow(session):  # each model turn takes 0.3 s, the whole request may take 0.5 s
        await anyio.sleep(0.3)
        return LlmTurn(text="", tool_calls=[call("list_branches")])

    client, _, _ = make_client(slow, request_timeout_s=0.5)
    response = ask(client, "branches?")
    assert response.status_code == 504


# --- health and CORS ------------------------------------------------------------------------


def test_health():
    client, _, _ = make_client(two_step([], "x"))
    assert client.get("/health").json()["status"] == "ok"


def test_deep_health_reports_dependencies():
    client, provider, _ = make_client(two_step([], "x"), mcp_down=True)
    provider.check_error = LlmUnavailable("down")
    checks = client.get("/health?deep=true").json()["checks"]
    assert checks == {"llm": "llm_unavailable", "mcp": "data_unavailable"}


def test_cors_allows_only_the_client_origin():
    client, _, _ = make_client(two_step([call("list_branches")], "ok"))
    allowed = client.options("/api/ask", headers={"Origin": "http://localhost:8080",
                                                  "Access-Control-Request-Method": "POST"})
    assert allowed.headers.get("access-control-allow-origin") == "http://localhost:8080"
    denied = client.options("/api/ask", headers={"Origin": "http://evil.example",
                                                 "Access-Control-Request-Method": "POST"})
    assert "access-control-allow-origin" not in denied.headers
    simple = ask(client, "branches?", headers={"Origin": "http://evil.example"})
    assert "access-control-allow-origin" not in simple.headers


# --- extra guards ---------------------------------------------------------------------------


def test_invented_sku_in_tool_call_is_refused_and_model_recovers():
    def script(session):
        if not session.tool_results:
            return LlmTurn(text="", tool_calls=[call("find_branches_with_product", sku="HB-FAKE-0001")])
        if len(session.tool_results) == 1:
            assert session.tool_results[0].is_error and "unverified_sku" in session.tool_results[0].content
            return LlmTurn(text="", tool_calls=[call("search_products", query="ssd")])
        if len(session.tool_results) == 2:
            return LlmTurn(text="", tool_calls=[call("find_branches_with_product", sku="HB-SSD-7101")])
        return LlmTurn(text="Dammam Waterfront has 15.")

    client, _, toolbox = make_client(script)
    data = ask(client, "which branch has the 1TB SSD?").json()
    assert [name for name, _ in toolbox.calls] == ["search_products", "find_branches_with_product"]
    assert data["tool_calls"][0]["error_code"] == "unverified_sku"  # refused, never sent to MCP
    assert data["answer"] == "Dammam Waterfront has 15."


def test_sku_from_the_question_is_allowed():
    client, _, toolbox = make_client(two_step([call("get_product", sku="HB-ZZZ-9999")], "Not found."))
    ask(client, "details of HB-ZZZ-9999")
    assert toolbox.calls == [("get_product", {"sku": "HB-ZZZ-9999"})]


def test_invented_sku_in_answer_is_challenged_then_refused():
    client, provider, _ = make_client(two_step([call("search_products", query="ssd")],
                                               "Buy HB-NOPE-1234, it is great."))
    data = ask(client, "recommend an ssd").json()
    assert data["status"] == "not_verified" and "HB-NOPE-1234" not in data["answer"]
    assert any("HB-NOPE-1234" in note for note in provider.sessions[0].notes)


def test_branch_contents_require_product_names():
    def script(session):
        if not session.tool_results:
            return LlmTurn(text="", tool_calls=[call("get_stock_by_branch", branch="Jeddah")])
        if not session.notes:
            return LlmTurn(text="Keyboards and laptops.")  # names guessed: must be challenged
        if len(session.tool_results) == 1:
            return LlmTurn(text="", tool_calls=[call("list_products", limit=100)])
        return LlmTurn(text="Mechanical Keyboard EN (HB-KBD-4101) - 3")

    client, provider, toolbox = make_client(script)
    data = ask(client, "what is in the Jeddah branch?").json()
    assert [name for name, _ in toolbox.calls] == ["get_stock_by_branch", "list_products"]
    assert data["answer"] == "Mechanical Keyboard EN (HB-KBD-4101) - 3"


def test_catalog_page_is_trimmed_to_branch_skus():
    import json

    big_catalog = {"count": 3, "products": [
        {"sku": "HB-KBD-4101", "name": "Mechanical Keyboard EN", "brand": "X", "category": "Accessories"},
        {"sku": "HB-LAP-1001", "name": "Holberton Student Laptop 14", "brand": "X", "category": "Laptops"},
        {"sku": "HB-USB-7202", "name": "USB Drive 128GB", "brand": "Y", "category": "Storage"}]}

    class Box(FakeToolbox):
        async def call(self, name, arguments):
            outcome = await super().call(name, arguments)
            if name == "list_products":
                outcome.content = json.dumps(big_catalog)
            return outcome

    seen = {}

    def script(session):
        if not session.tool_results:
            return LlmTurn(text="", tool_calls=[call("get_stock_by_branch", branch="Jeddah")])
        if len(session.tool_results) == 1:
            return LlmTurn(text="", tool_calls=[call("list_products", limit=100)])
        seen["catalog"] = json.loads(session.tool_results[1].content)
        return LlmTurn(text="Mechanical Keyboard EN (HB-KBD-4101) - 3")

    client, _, _ = make_client(script, toolbox=Box())
    ask(client, "what is in Jeddah?")
    assert [p["sku"] for p in seen["catalog"]["products"]] == ["HB-KBD-4101"]
    assert "brand" not in seen["catalog"]["products"][0]


# --- exact names ----------------------------------------------------------------------------

from app.agent import collect_names, fix_names  # noqa: E402

NAMES = {"Riyadh Center", "Jeddah Corniche", "Dammam Waterfront", "Holberton Student Laptop 14"}


@pytest.mark.parametrize("answer, expected", [
    ("يمكنك زيارة فرع رiyadh center.", "يمكنك زيارة فرع Riyadh Center."),
    ("زر فرع riyadh center لجميع منتجاتك", "زر فرع Riyadh Center لجميع منتجاتك"),
    ("Visit RIYADH  CENTER today", "Visit Riyadh Center today"),
    ("في فرع جدة Corniche يوجد", "في فرع Jeddah Corniche يوجد"),
    ("يمكنك زيارة فرع الرياض Center، حيث يتوفر", "يمكنك زيارة فرع Riyadh Center، حيث يتوفر"),
    ("في المركز Center التجاري", "في المركز Center التجاري"),  # no "فرع": not a branch mention
    ("Riyadh Center أو فرع الدمام Waterfront", "Riyadh Center أو فرع Dammam Waterfront"),
    ("**Dammam Waterfront** - 15", "**Dammam Waterfront** - 15"),
    ("اللابتوب holberton student laptop 14 متوفر", "اللابتوب Holberton Student Laptop 14 متوفر"),
])
def test_fix_names(answer, expected):
    branches = {"Riyadh Center", "Jeddah Corniche", "Dammam Waterfront"}
    assert fix_names(answer, NAMES, branches) == expected


def test_collect_names_from_tool_results():
    names = set()
    collect_names('{"single_branch_options":[{"branch":{"branch_id":1,"name":"Riyadh Center"}}],'
                  '"products":[{"sku":"HB-LAP-1001","name":"Holberton Student Laptop 14"}],"summary":"x"}', names)
    assert names == {"Riyadh Center", "Holberton Student Laptop 14"}


def test_garbled_branch_name_is_fixed_in_answer():
    import json

    class Box(FakeToolbox):
        async def call(self, name, arguments):
            outcome = await super().call(name, arguments)
            outcome.content = json.dumps({"single_branch_options": [
                {"branch": {"branch_id": 1, "name": "Riyadh Center"}, "covers_all": True}]})
            return outcome

    client, _, _ = make_client(two_step([call("find_branches_for_order", items=[])], "زر فرع رiyadh center."),
                               toolbox=Box())
    assert ask(client, "أبغى 3 لابتوب").json()["answer"] == "زر فرع Riyadh Center."
