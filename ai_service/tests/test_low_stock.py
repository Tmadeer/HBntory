"""'What is running low in a branch?' with a fake LLM: get_low_stock, real names, clean answer."""

import json

from app.agent import BRANCH_SKU_TOOLS, INTERNAL_WORDS, SYSTEM_PROMPT
from app.llm import LlmTurn
from tests.conftest import FakeToolbox, call, make_client

CATALOG = {"count": 3, "products": [
    {"sku": "HB-MSE-4201", "name": "Wireless Mouse", "category": "Accessories", "unit_price": 24.99},
    {"sku": "HB-LAP-1001", "name": "Holberton Student Laptop 14", "category": "Laptops", "unit_price": 799.0},
    {"sku": "HB-USB-7202", "name": "USB Drive 128GB", "category": "Storage", "unit_price": 12.0}]}


class LowStockBox(FakeToolbox):
    def __init__(self, items):
        super().__init__()
        self.items = items

    async def call(self, name, arguments):
        outcome = await super().call(name, arguments)
        if name == "get_low_stock":
            outcome.content = json.dumps({"branch": {"branch_id": 1, "name": "Riyadh Center"},
                                          "threshold": arguments.get("threshold", 3),
                                          "count": len(self.items), "items": self.items})
        elif name == "list_products":
            outcome.content = json.dumps(CATALOG)
        return outcome


def ask(client, question):
    return client.post("/api/ask", json={"question": question}).json()


def test_prompt_covers_the_running_low_question():
    assert "running low" in SYSTEM_PROMPT and "get_low_stock" in SYSTEM_PROMPT
    assert "get_low_stock" in INTERNAL_WORDS and "get_low_stock" in BRANCH_SKU_TOOLS


def test_low_stock_answer_must_use_real_names_and_gets_a_trimmed_catalog():
    seen = {}

    def script(session):
        if not session.tool_results:
            return LlmTurn(text="", tool_calls=[call("get_low_stock", branch="Riyadh", threshold=3)])
        if not session.notes:
            return LlmTurn(text="الماوس قرب يخلص.")  # names guessed: must be challenged
        if len(session.tool_results) == 1:
            return LlmTurn(text="", tool_calls=[call("list_products", limit=100)])
        seen["catalog"] = json.loads(session.tool_results[1].content)
        return LlmTurn(text="استخدمت get_low_stock: Wireless Mouse (HB-MSE-4201) - 1")

    toolbox = LowStockBox([{"sku": "HB-MSE-4201", "quantity": 1}])
    client, provider, _ = make_client(script, toolbox=toolbox)
    data = ask(client, "وش اللي قرب يخلص في فرع الرياض؟")

    assert [name for name, _ in toolbox.calls] == ["get_low_stock", "list_products"]
    assert toolbox.calls[0][1] == {"branch": "Riyadh", "threshold": 3}
    # The model was asked to fetch the names before its answer was accepted.
    assert provider.sessions[0].notes and "list_products" in provider.sessions[0].notes[0]
    # The catalog page was trimmed to the branch's low-stock SKUs (fast on a CPU model).
    assert [p["sku"] for p in seen["catalog"]["products"]] == ["HB-MSE-4201"]
    # The tool name the model wrote is scrubbed; the real name and SKU stay.
    assert "get_low_stock" not in data["answer"]
    assert "Wireless Mouse (HB-MSE-4201) - 1" in data["answer"]
    assert data["status"] == "ok"
    assert [t["tool"] for t in data["tool_calls"]] == ["get_low_stock", "list_products"]


def test_low_stock_catalog_keeps_its_order_and_quantities():
    seen = {}

    def script(session):
        if not session.tool_results:
            return LlmTurn(text="", tool_calls=[call("get_low_stock", branch="Jeddah", threshold=5)])
        if len(session.tool_results) == 1:
            return LlmTurn(text="", tool_calls=[call("list_products", limit=100)])
        seen["catalog"] = json.loads(session.tool_results[1].content)
        return LlmTurn(text="Holberton Student Laptop 14 (HB-LAP-1001) - 2\nWireless Mouse (HB-MSE-4201) - 4")

    # The catalog lists the mouse first; get_low_stock put the laptop first (lower quantity).
    toolbox = LowStockBox([{"sku": "HB-LAP-1001", "quantity": 2}, {"sku": "HB-MSE-4201", "quantity": 4}])
    client, _, _ = make_client(script, toolbox=toolbox)
    ask(client, "what is running low in Jeddah?")
    catalog = seen["catalog"]
    assert [(p["sku"], p["quantity"]) for p in catalog["products"]] == [("HB-LAP-1001", 2), ("HB-MSE-4201", 4)]
    assert "RUNNING LOW" in catalog["note"] and "below 5" in catalog["note"]
    assert "HB-USB-7202" not in json.dumps(catalog)  # not in the branch list: trimmed away


def test_empty_low_stock_list_needs_no_names():
    def script(session):
        if not session.tool_results:
            return LlmTurn(text="", tool_calls=[call("get_low_stock", branch="Dammam", threshold=1)])
        return LlmTurn(text="لا يوجد منتج قرب يخلص في فرع Dammam Waterfront.")

    toolbox = LowStockBox([])
    client, provider, _ = make_client(script, toolbox=toolbox)
    data = ask(client, "وش اللي باقي منه أقل من 1 في فرع الدمام؟")

    assert [name for name, _ in toolbox.calls] == ["get_low_stock"]
    assert provider.sessions[0].notes == []  # nothing to name, so no extra (slow) catalog call
    assert "لا يوجد منتج" in data["answer"]


def test_low_stock_tool_error_is_not_guessed():
    def script(session):
        if not session.tool_results:
            return LlmTurn(text="", tool_calls=[call("get_low_stock", branch="Riyadh")])
        return LlmTurn(text="This information is not available right now.")

    client, _, _ = make_client(script, toolbox=FakeToolbox(errors={"get_low_stock": "database_unavailable"}))
    data = ask(client, "what is running low in Riyadh?")
    assert data["status"] == "partial"
    assert data["tool_calls"][0]["ok"] is False and data["tool_calls"][0]["error_code"] == "database_unavailable"
    assert "not available" in data["answer"]


def test_threshold_key_is_worded_in_the_answer():
    def script(session):
        if not session.tool_results:
            return LlmTurn(text="", tool_calls=[call("get_low_stock", branch="Riyadh", threshold=5)])
        if len(session.tool_results) == 1:
            return LlmTurn(text="", tool_calls=[call("list_products", limit=100)])
        return LlmTurn(text="- threshold: 5\n- Wireless Mouse (HB-MSE-4201): 1")

    toolbox = LowStockBox([{"sku": "HB-MSE-4201", "quantity": 1}])
    client, _, _ = make_client(script, toolbox=toolbox)
    data = ask(client, "وش اللي باقي منه أقل من 5 في فرع الرياض؟")
    assert data["answer"] == "- الحد: 5\n- Wireless Mouse (HB-MSE-4201): 1"
