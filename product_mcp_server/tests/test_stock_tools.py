"""Stock tools through an in-process MCP client, on an in-memory SQLite copy of the schema."""

from types import SimpleNamespace

import httpx
import pytest
from mcp import Client
from sqlalchemy import create_engine

from hbntory_mcp import stock as stock_module
from hbntory_mcp.products import ProductApi, ProductTools
from hbntory_mcp.schemas import Branch
from hbntory_mcp.server import build_server
from hbntory_mcp.stock import StockRepository, StockTools, plan_order
from tests.conftest import assert_error, call

pytestmark = pytest.mark.anyio

ORDER = [{"sku": "HB-LAP-1001", "quantity": 3}, {"sku": "HB-MON-2101", "quantity": 2},
         {"sku": "HB-KBD-4101", "quantity": 4}]


# --- list_branches / get_stock_by_branch -------------------------------------------------------


async def test_list_branches(client):
    is_error, data = await call(client, "list_branches")
    assert not is_error and data["count"] == 3
    assert [b["name"] for b in data["branches"]] == ["Dammam Waterfront", "Jeddah Corniche", "Riyadh Center"]


@pytest.mark.parametrize("branch", ["1", "Riyadh Center", "riyadh center", "riyadh", " Riyadh "])
async def test_get_stock_by_branch_by_id_or_name(client, branch):
    is_error, data = await call(client, "get_stock_by_branch", {"branch": branch})
    assert not is_error and data["branch"]["name"] == "Riyadh Center"
    assert data["items"] == [
        {"sku": "HB-KBD-4101", "quantity": 10}, {"sku": "HB-LAP-1001", "quantity": 5},
        {"sku": "HB-MON-2101", "quantity": 4}, {"sku": "HB-MSE-4201", "quantity": 1},
    ]
    assert data["count"] == 4


async def test_get_stock_by_branch_hides_zero_quantities(client):
    data = (await call(client, "get_stock_by_branch", {"branch": "Dammam Waterfront"}))[1]
    assert "HB-OLD-1301" not in {i["sku"] for i in data["items"]}


@pytest.mark.parametrize("branch", ["Mecca", "99", "a"])  # "a" matches several branches: ambiguous
async def test_get_stock_by_branch_not_found(client, branch):
    is_error, data = await call(client, "get_stock_by_branch", {"branch": branch})
    assert_error(is_error, data, "branch_not_found", False)
    assert "Riyadh Center" in data["error"]["message"]  # lists the valid names for the agent


async def test_get_stock_by_branch_empty_input(client):
    assert_error(*await call(client, "get_stock_by_branch", {"branch": "  "}), "invalid_input", False)

# --- get_low_stock ----------------------------------------------------------------------------


async def test_get_low_stock_default_threshold(client):
    is_error, data = await call(client, "get_low_stock", {"branch": "Riyadh Center"})
    assert not is_error and data["threshold"] == 3
    assert data["items"] == [{"sku": "HB-MSE-4201", "quantity": 1}]
    assert data["count"] == 1


async def test_get_low_stock_sorted_lowest_first(client):
    is_error, data = await call(client, "get_low_stock", {"branch": "Jeddah Corniche", "threshold": 5})
    assert not is_error
    assert data["items"] == [
        {"sku": "HB-LAP-1001", "quantity": 2}, {"sku": "HB-KBD-4101", "quantity": 3},
        {"sku": "HB-SSD-7101", "quantity": 4},
    ]
    assert data["count"] == 3


async def test_get_low_stock_hides_zero_quantities(client):
    is_error, data = await call(client, "get_low_stock", {"branch": "Dammam Waterfront", "threshold": 5})
    assert not is_error
    assert "HB-OLD-1301" not in {i["sku"] for i in data["items"]}
    assert data["items"] == [{"sku": "HB-KBD-4101", "quantity": 1}]


async def test_get_low_stock_invalid_threshold(client):
    assert_error(*await call(client, "get_low_stock", {"branch": "Riyadh Center", "threshold": 0}), "invalid_input", False)

# --- find_branches_with_product ---------------------------------------------------------------


async def test_find_branches_with_product(client):
    is_error, data = await call(client, "find_branches_with_product", {"sku": "hb-kbd-4101"})
    assert not is_error
    assert data["sku"] == "HB-KBD-4101" and data["total_quantity"] == 14 and data["branch_count"] == 3
    assert [(b["name"], b["quantity"]) for b in data["branches"]] == [
        ("Riyadh Center", 10), ("Jeddah Corniche", 3), ("Dammam Waterfront", 1)]


async def test_find_branches_with_product_none_in_stock(client):
    is_error, data = await call(client, "find_branches_with_product", {"sku": "HB-OLD-1301"})
    assert not is_error and data["branches"] == [] and data["total_quantity"] == 0


async def test_find_branches_with_product_invalid_sku(client):
    assert_error(*await call(client, "find_branches_with_product", {"sku": "nope"}), "invalid_input", False)


# --- find_branches_for_order ------------------------------------------------------------------


async def test_order_covered_by_one_branch(client):
    is_error, data = await call(client, "find_branches_for_order", {"items": ORDER})
    assert not is_error
    assert data["single_branch_available"] is True
    assert [o["branch"]["name"] for o in data["single_branch_options"]] == ["Riyadh Center"]
    assert data["multi_branch_plan"] is None and data["unavailable_items"] == []
    assert "Riyadh Center" in data["summary"]


async def test_order_needs_two_branches_with_allocation(client):
    items = [{"sku": "HB-LAP-1001", "quantity": 6}, {"sku": "HB-SSD-7101", "quantity": 2}]
    data = (await call(client, "find_branches_for_order", {"items": items}))[1]
    assert data["single_branch_available"] is False
    plan = data["multi_branch_plan"]
    assert plan["complete"] is True and plan["branch_count"] == 2
    assert {b["name"] for b in plan["branches"]} == {"Riyadh Center", "Jeddah Corniche"}
    supplied = {}
    for a in plan["allocation"]:
        supplied[a["sku"]] = supplied.get(a["sku"], 0) + a["quantity"]
    assert supplied == {"HB-LAP-1001": 6, "HB-SSD-7101": 2}
    assert data["closest_branches"][0]["covers_all"] is False
    assert "2 branches" in data["summary"]


async def test_order_impossible_reports_shortfall(client):
    items = [{"sku": "HB-LAP-1001", "quantity": 50}, {"sku": "HB-MSE-4201", "quantity": 1}]
    data = (await call(client, "find_branches_for_order", {"items": items}))[1]
    assert data["single_branch_available"] is False
    assert data["unavailable_items"] == [{"sku": "HB-LAP-1001", "requested": 50, "available": 7, "missing": 43}]
    assert data["multi_branch_plan"]["complete"] is False
    assert "Not enough stock anywhere" in data["summary"]


async def test_order_of_product_nobody_has(client):
    data = (await call(client, "find_branches_for_order", {"items": [{"sku": "HB-OLD-1301", "quantity": 1}]}))[1]
    assert data["multi_branch_plan"] is None
    assert data["unavailable_items"][0]["available"] == 0


async def test_duplicate_skus_are_merged(client):
    items = [{"sku": "HB-LAP-1001", "quantity": 2}, {"sku": "hb-lap-1001", "quantity": 2}]
    data = (await call(client, "find_branches_for_order", {"items": items}))[1]
    assert data["requested"] == [{"sku": "HB-LAP-1001", "quantity": 4}]
    assert [o["branch"]["name"] for o in data["single_branch_options"]] == ["Riyadh Center"]


@pytest.mark.parametrize(
    "items",
    [[], [{"sku": "HB-LAP-1001", "quantity": 0}], [{"sku": "HB-LAP-1001", "quantity": -2}],
     [{"sku": "bad sku", "quantity": 1}], [{"sku": f"HB-T-{i:04d}", "quantity": 1} for i in range(21)]],
)
async def test_order_invalid_input(client, items):
    assert_error(*await call(client, "find_branches_for_order", {"items": items}), "invalid_input", False)


def test_plan_order_prefers_fewest_branches():
    branches = [Branch(branch_id=i, name=n) for i, n in [(1, "A"), (2, "B"), (3, "C")]]
    rows = [SimpleNamespace(id=b, name=n, location=None, product_sku=s, quantity=q) for b, n, s, q in [
        (1, "A", "X-1", 1), (2, "B", "X-1", 1), (3, "C", "X-1", 5), (1, "A", "Y-1", 3), (3, "C", "Y-1", 1),
    ]]
    plan = plan_order({"X-1": 4, "Y-1": 3}, rows, branches)
    assert plan.multi_branch_plan.branch_count == 2
    assert {b.name for b in plan.multi_branch_plan.branches} == {"A", "C"}


# --- database unavailable ---------------------------------------------------------------------


@pytest.fixture
async def broken_db_client(fake_api, tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path}/missing/dir/db.sqlite")  # cannot be opened
    api = ProductApi("http://products.test", transport=httpx.MockTransport(fake_api.handler))
    async with Client(build_server(ProductTools(api), StockTools(StockRepository(engine)))) as c:
        yield c


@pytest.mark.parametrize(
    "tool, args",
    [("list_branches", {}), ("get_stock_by_branch", {"branch": "1"}),
     ("find_branches_with_product", {"sku": "HB-LAP-1001"}), ("find_branches_for_order", {"items": ORDER})],
)
async def test_database_unavailable(broken_db_client, tool, args):
    is_error, data = await call(broken_db_client, tool, args)
    assert_error(is_error, data, "database_unavailable", True)


def test_users_table_is_never_declared():
    assert set(stock_module.metadata.tables) == {"branches", "stock"}
