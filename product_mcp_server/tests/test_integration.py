"""Integration: the real product_mcp_server container over Streamable HTTP (docker compose stack).

Skipped automatically when http://localhost:8002/health is not reachable.
Assertions about quantities are checked against the server's own stock tools, so they hold
even after somebody changes stock in the Backoffice.
"""

import os

import httpx
import pytest
from mcp import Client

from tests.conftest import assert_error, call

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

MCP_URL = os.environ.get("MCP_TEST_URL", "http://localhost:8002/mcp")
ORDER = [{"sku": "HB-LAP-1001", "quantity": 3}, {"sku": "HB-MON-2101", "quantity": 2},
         {"sku": "HB-KBD-4101", "quantity": 4}]


@pytest.fixture(scope="module")
def mcp_url():
    try:
        ok = httpx.get(MCP_URL.rsplit("/mcp", 1)[0] + "/health", timeout=3).status_code == 200
    except httpx.HTTPError:
        ok = False
    if not ok:
        pytest.skip(f"MCP server not reachable at {MCP_URL}: run `docker compose up -d`")
    return MCP_URL


@pytest.fixture
async def live(mcp_url):
    async with Client(mcp_url) as c:
        yield c


async def test_tools_over_http(live):
    names = {t.name for t in (await live.list_tools()).tools}
    assert len(names) == 8 and "find_branches_for_order" in names


async def test_list_products_real_catalog(live):
    data = (await call(live, "list_products", {"limit": 100}))[1]
    every = (await call(live, "list_products", {"limit": 100, "include_discontinued": True}))[1]
    assert data["count"] < every["count"] == 40  # catalog: 40 products, discontinued hidden by default
    assert all(not p["discontinued"] for p in data["products"])


async def test_get_product_and_not_found(live):
    is_error, data = await call(live, "get_product", {"sku": "HB-LAP-1001"})
    assert not is_error and data["name"] == "Holberton Student Laptop 14"
    assert_error(*await call(live, "get_product", {"sku": "HB-NOPE-0000"}), "product_not_found", False)
    old = (await call(live, "get_product", {"sku": "HB-OLD-1301"}))[1]
    assert old["discontinued"] is True


async def test_search_products_real(live):
    data = (await call(live, "search_products", {"query": "wireless mouse"}))[1]
    assert data["products"][0]["sku"] == "HB-MSE-4201"


async def test_stock_tools_real_database(live):
    branches = (await call(live, "list_branches"))[1]
    assert branches["count"] >= 2
    first = branches["branches"][0]
    stock = (await call(live, "get_stock_by_branch", {"branch": first["name"]}))[1]
    assert stock["branch"] == first and all(i["quantity"] > 0 for i in stock["items"])
    assert_error(*await call(live, "get_stock_by_branch", {"branch": "No Such Branch"}), "branch_not_found", False)


async def test_find_branches_with_product_matches_branch_stock(live):
    data = (await call(live, "find_branches_with_product", {"sku": "HB-KBD-4101"}))[1]
    for branch in data["branches"]:
        stock = (await call(live, "get_stock_by_branch", {"branch": str(branch["branch_id"])}))[1]
        assert {"sku": "HB-KBD-4101", "quantity": branch["quantity"]} in stock["items"]


async def test_find_branches_for_order_is_consistent_with_stock(live):
    plan = (await call(live, "find_branches_for_order", {"items": ORDER}))[1]
    wanted = {i["sku"]: i["quantity"] for i in ORDER}
    for option in plan["single_branch_options"]:
        stock = (await call(live, "get_stock_by_branch", {"branch": str(option["branch"]["branch_id"])}))[1]
        have = {i["sku"]: i["quantity"] for i in stock["items"]}
        assert all(have.get(sku, 0) >= qty for sku, qty in wanted.items())
    assert plan["summary"]


class _DelayTransport(httpx.AsyncHTTPTransport):
    """Test-only: adds the API's simulate_delay_ms switch (the tools never send it)."""

    def __init__(self, delay_ms: int):
        super().__init__()
        self.delay_ms = delay_ms

    async def handle_async_request(self, request):
        request.url = request.url.copy_merge_params({"simulate_delay_ms": str(self.delay_ms)})
        return await super().handle_async_request(request)


async def test_real_slow_api_within_and_beyond_timeout(mcp_url):
    from hbntory_mcp.errors import ToolFailure
    from hbntory_mcp.products import ProductApi, ProductTools

    base = os.environ.get("PRODUCT_API_TEST_URL", "http://localhost:5001")
    patient = ProductTools(ProductApi(base, read_timeout=5, transport=_DelayTransport(2000)))
    assert (await patient.get_product("HB-LAP-1001")).sku == "HB-LAP-1001"  # 2 s delay < 5 s timeout

    impatient = ProductTools(ProductApi(base, read_timeout=1, transport=_DelayTransport(2500)))
    with pytest.raises(ToolFailure) as failure:
        await impatient.get_product("HB-LAP-1001")
    assert failure.value.code == "product_api_timeout" and failure.value.retryable
