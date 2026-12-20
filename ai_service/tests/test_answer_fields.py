"""Field names of tool results never reach the customer, and the catalog status is worded clearly."""

import json

import pytest

from app.agent import SYSTEM_PROMPT, catalog_status_of, clean_fields
from app.mcp_tools import ToolOutcome
from tests.conftest import FakeToolbox, call, make_client, two_step

ACTIVE_AR, DISC_AR = "منتج مستمر في الكتالوج", "متوقف عن البيع"
ACTIVE_EN, DISC_EN = "Active in the catalog", "Discontinued (no longer sold)"
FIELD_NAMES = ["discontinued", "unit_price", "supplier_id", "product_sku", "branch_id", "weight_kg",
               "updated_at", "supplier_name", "total_quantity", "true", "false"]


def assert_clean(answer: str) -> None:
    lowered = answer.lower()
    leaked = [name for name in FIELD_NAMES if name in lowered]
    assert not leaked, f"{leaked} leaked into: {answer!r}"


@pytest.mark.parametrize("answer, expected", [
    ("- الحالة: غير مُعلّق (discontinued: false)", f"- الحالة: {ACTIVE_AR}"),
    ("- discontinued: true", f"- الحالة: {DISC_AR}"),
    ('- "discontinued": false', f"- الحالة: {ACTIVE_AR}"),
    ("- **الحالة:** متوفر (discontinued=false)", f"- **الحالة:** {ACTIVE_AR}"),
    ("- **الحالة**: متوفر (discontinued: false)", f"- **الحالة**: {ACTIVE_AR}"),
    ("- **discontinued**: true", f"- **الحالة**: {DISC_AR}"),
    ("المنتج (discontinued: true) لم يعد يباع.", f"المنتج ({DISC_AR}) لم يعد يباع."),
])
def test_discontinued_is_worded_in_arabic(answer, expected):
    assert clean_fields(answer, arabic=True) == expected


def test_discontinued_is_worded_in_english():
    assert clean_fields("- Status: available (discontinued: false)", arabic=False) == f"- Status: {ACTIVE_EN}"
    assert clean_fields("- discontinued: true", arabic=False) == f"- Status: {DISC_EN}"
    # A plain English sentence keeps the normal word.
    assert clean_fields("This product is discontinued.", arabic=False) == "This product is discontinued."


@pytest.mark.parametrize("status, phrase", [(False, ACTIVE_AR), (True, DISC_AR)])
def test_status_line_is_rewritten_from_the_tool_data(status, phrase):
    # The model called the catalog status "available": the real value from get_product wins.
    answer = clean_fields("- الاسم: X\n- الحالة: متوفر", arabic=True, catalog_status={"HB-X-1": status})
    assert answer == f"- الاسم: X\n- الحالة: {phrase}"
    assert "متوفر" not in answer


def test_gloss_after_the_status_phrase_is_removed():
    answer = clean_fields("المنتج متوقف عن البيع (لا يُباع anymore). وزنه 0.08 كجم.", arabic=True)
    assert answer == "المنتج متوقف عن البيع. وزنه 0.08 كجم."


def test_status_word_available_is_never_used_for_the_catalog_status():
    answer = clean_fields("- حالة المنتج: غير متوفر", arabic=True, catalog_status={"HB-OLD-1301": True})
    assert answer == f"- حالة المنتج: {DISC_AR}"


def test_status_line_is_left_alone_without_data():
    # No key and no get_product data: nothing to correct it from.
    assert clean_fields("- الحالة: متوفر", arabic=True) == "- الحالة: متوفر"


def test_field_keys_become_labels_and_ids_are_removed():
    answer = clean_fields(
        "- السعر: 799.0 USD (unit_price)\n- supplier_id: 3\n- المورد: Holberton Tools Co. (supplier_name)\n"
        "- product_sku: HB-LAP-1001\n- weight_kg: 1.35\n- الفرع: Riyadh Center (branch_id: 1)",
        arabic=True)
    assert answer == ("- السعر: 799.0 USD\n- المورد: Holberton Tools Co.\n- SKU: HB-LAP-1001\n"
                      "- الوزن (كجم): 1.35\n- الفرع: Riyadh Center")
    assert_clean(answer)


def test_english_answer_gets_english_labels():
    answer = clean_fields("unit_price: 799.0, currency: USD, updated_at: 2026-05-22", arabic=False)
    assert answer == "price: 799.0, currency: USD, last updated: 2026-05-22"


def test_clean_answer_is_unchanged():
    text = "تفاصيل المنتج:\n- الاسم: Holberton Student Laptop 14\n- السعر: 799.0 USD\n- الوزن: 1.35 كجم"
    assert clean_fields(text, arabic=True, catalog_status={"HB-LAP-1001": False}) == text


def test_catalog_status_of():
    assert catalog_status_of(json.dumps({"sku": "hb-old-1301", "discontinued": True})) == {"HB-OLD-1301": True}
    assert catalog_status_of(json.dumps({"error": {"code": "product_not_found"}})) == {}
    assert catalog_status_of("not json") == {}


def test_system_prompt_forbids_field_names_and_defines_the_status_words():
    for text in ("discontinued", "unit_price", "supplier_id", "true/false", ACTIVE_AR, DISC_AR, "متوفر"):
        assert text in SYSTEM_PROMPT


class StatusToolbox(FakeToolbox):
    def __init__(self, discontinued: bool):
        super().__init__()
        self.discontinued = discontinued

    async def call(self, name, arguments):
        if name == "get_product":
            self.calls.append((name, arguments))
            sku = arguments.get("sku", "HB-OLD-1301")
            return ToolOutcome(True, json.dumps({"sku": sku, "name": "Legacy Item", "unit_price": 9.0,
                                                 "supplier_id": 4, "discontinued": self.discontinued}))
        return await super().call(name, arguments)


@pytest.mark.parametrize("discontinued, phrase", [(True, DISC_AR), (False, ACTIVE_AR)])
def test_api_answer_has_no_field_names(discontinued, phrase):
    leaky = ("تفاصيل المنتج:\n- الاسم: Legacy Item\n- unit_price: 9.0 USD\n- supplier_id: 4\n"
             f"- الحالة: متوفر (discontinued: {str(discontinued).lower()})")
    client, _, _ = make_client(two_step([call("get_product", sku="HB-OLD-1301")], leaky),
                               toolbox=StatusToolbox(discontinued))
    answer = client.post("/api/ask", json={"question": "أعطني تفاصيل HB-OLD-1301"}).json()["answer"]
    assert f"- الحالة: {phrase}" in answer
    assert "- السعر: 9.0 USD" in answer
    assert "متوفر" not in answer
    assert_clean(answer)
