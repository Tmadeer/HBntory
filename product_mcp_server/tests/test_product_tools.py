"""Product tools through an in-process MCP client, with a fake Product API."""

import pytest

from tests.conftest import assert_error, call

pytestmark = pytest.mark.anyio

SUMMARY_FIELDS = {"sku", "name", "category", "brand", "unit_price", "currency", "discontinued"}


# --- server surface -------------------------------------------------------------------------


async def test_tools_are_listed_with_schemas_and_read_only_hints(client):
    tools = {t.name: t for t in (await client.list_tools()).tools}
    assert set(tools) == {
        "list_products", "get_product", "search_products",
        "list_branches", "get_stock_by_branch", "find_branches_with_product", "find_branches_for_order", "get_low_stock",
    }
    for tool in tools.values():
        assert tool.description and len(tool.description) > 30
        assert tool.output_schema and tool.output_schema.get("type") == "object"
        assert tool.annotations.read_only_hint is True
        assert tool.annotations.destructive_hint is False


async def test_simulation_switches_are_not_exposed(client):
    for tool in (await client.list_tools()).tools:
        params = set(tool.input_schema.get("properties", {}))
        assert not params & {"force_error", "simulate_delay_ms"}, tool.name


# --- list_products ----------------------------------------------------------------------------


async def test_list_products_fields_and_pagination(client, fake_api):
    is_error, data = await call(client, "list_products", {"limit": 2})
    assert not is_error
    assert data["count"] == 5 and data["limit"] == 2 and data["offset"] == 0
    assert data["has_more"] is True and data["next_offset"] == 2
    assert all(set(p) == SUMMARY_FIELDS for p in data["products"])
    last = (await call(client, "list_products", {"limit": 2, "offset": 4}))[1]
    assert last["has_more"] is False and last["next_offset"] is None and len(last["products"]) == 1


async def test_list_products_filters(client, fake_api):
    data = (await call(client, "list_products", {"category": "Laptops", "include_discontinued": True}))[1]
    assert {p["sku"] for p in data["products"]} == {"HB-LAP-1001", "HB-OLD-1301"}
    data = (await call(client, "list_products", {"query": "mouse"}))[1]
    assert [p["sku"] for p in data["products"]] == ["HB-MSE-4201"]
    request = fake_api.calls[-1]
    assert request.url.params["q"] == "mouse"


async def test_list_products_excludes_discontinued_by_default(client):
    data = (await call(client, "list_products", {"limit": 100}))[1]
    assert "HB-OLD-1301" not in {p["sku"] for p in data["products"]}


async def test_only_whitelisted_params_reach_the_api(client, fake_api):
    await call(client, "list_products", {"category": "Laptops", "query": "x"})
    await call(client, "search_products", {"query": "laptop"})
    await call(client, "get_product", {"sku": "HB-LAP-1001"})
    for request in fake_api.calls:
        assert set(request.url.params) <= {"category", "q", "include_discontinued", "limit", "offset"}


@pytest.mark.parametrize("args", [{"limit": 0}, {"limit": 101}, {"offset": -1}, {"category": "x" * 65}])
async def test_list_products_invalid_input(client, args):
    assert_error(*await call(client, "list_products", args), "invalid_input", False)


async def test_empty_catalog_page_is_not_an_error(client):
    is_error, data = await call(client, "list_products", {"category": "Nothing"})
    assert not is_error and data["count"] == 0 and data["products"] == []


# --- get_product ------------------------------------------------------------------------------


async def test_get_product_details(client):
    is_error, data = await call(client, "get_product", {"sku": " hb-lap-1001 "})
    assert not is_error
    assert data["sku"] == "HB-LAP-1001" and data["unit_price"] == 799.0
    assert data["supplier_name"] == "Holberton Tools Co." and data["tags"] == ["student"]
    assert "secret@example.test" not in str(data)  # supplier contact data is not exposed
    assert "supplier" not in data and "id" not in data


async def test_get_discontinued_product(client):
    data = (await call(client, "get_product", {"sku": "HB-OLD-1301"}))[1]
    assert data["discontinued"] is True


async def test_get_product_not_found(client):
    is_error, data = await call(client, "get_product", {"sku": "HB-NOPE-0000"})
    assert_error(is_error, data, "product_not_found", False)
    assert "HB-NOPE-0000" in data["error"]["message"]


@pytest.mark.parametrize("sku", ["", "   ", "1", "laptop", "HB LAP 1001", "HB-LAP-1001;DROP"])
async def test_get_product_invalid_sku(client, fake_api, sku):
    assert_error(*await call(client, "get_product", {"sku": sku}), "invalid_input", False)
    assert fake_api.calls == []


@pytest.mark.parametrize(
    "mode, code, calls",
    [("error503", "product_api_unavailable", 2), ("down", "product_api_unavailable", 2),
     ("timeout", "product_api_timeout", 1), ("connect_timeout", "product_api_unavailable", 1),
     ("badjson", "product_api_unavailable", 1)],
)
async def test_get_product_when_api_fails(client, fake_api, mode, code, calls):
    fake_api.mode = mode
    is_error, data = await call(client, "get_product", {"sku": "HB-LAP-1001"})
    assert_error(is_error, data, code, True)
    assert "do not guess" in data["error"]["message"]
    assert len(fake_api.calls) == calls  # one retry for 5xx / connection errors, none for timeouts


@pytest.mark.parametrize("tool, args", [("list_products", {}), ("search_products", {"query": "laptop"})])
async def test_list_and_search_when_api_down(client, fake_api, tool, args):
    fake_api.mode = "error503"
    assert_error(*await call(client, tool, args), "product_api_unavailable", True)


# --- search_products --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "query, first",
    [("HB-MSE-4201", "HB-MSE-4201"), ("mouse", "HB-MSE-4201"), ("storage", "HB-SSD-7101"),
     ("lab monitor", "HB-MON-2101"), ("LabForge", "HB-MON-2101"), ("kbd", "HB-KBD-4101")],
)
async def test_search_by_sku_name_category_brand(client, query, first):
    is_error, data = await call(client, "search_products", {"query": query})
    assert not is_error and data["products"][0]["sku"] == first


async def test_search_category_returns_all_in_category(client):
    data = (await call(client, "search_products", {"query": "accessories"}))[1]
    assert {p["sku"] for p in data["products"]} == {"HB-KBD-4101", "HB-MSE-4201"}


async def test_search_discontinued_only_on_request(client):
    assert (await call(client, "search_products", {"query": "legacy"}))[1]["count"] == 0
    data = (await call(client, "search_products", {"query": "legacy", "include_discontinued": True}))[1]
    assert data["products"][0]["sku"] == "HB-OLD-1301"


async def test_search_no_match(client):
    is_error, data = await call(client, "search_products", {"query": "spaceship"})
    assert not is_error and data["count"] == 0


@pytest.mark.parametrize("query", ["", "   ", "x" * 65])
async def test_search_invalid_query(client, query):
    assert_error(*await call(client, "search_products", {"query": query}), "invalid_input", False)


@pytest.mark.parametrize("query, sku", [("wireless mice", "HB-MSE-4201"), ("laptops", "HB-LAP-1001"),
                                        ("external ssds", "HB-SSD-7101"), ("keyboards", "HB-KBD-4101")])
async def test_search_handles_plurals(client, query, sku):
    data = (await call(client, "search_products", {"query": query}))[1]
    assert sku in [p["sku"] for p in data["products"]]
