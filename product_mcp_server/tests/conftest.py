"""Unit-test fixtures: fake Product API (httpx.MockTransport) + in-memory SQLite stock DB.

Tools are called through a real in-process MCP Client, so schemas, annotations and the error
shape are exercised exactly as an MCP client sees them.
"""

from __future__ import annotations

import json

import httpx
import pytest
from mcp import Client
from sqlalchemy import create_engine, insert
from sqlalchemy.pool import StaticPool

from hbntory_mcp.products import ProductApi, ProductTools
from hbntory_mcp.server import build_server
from hbntory_mcp.stock import StockRepository, StockTools, branches_table, metadata, stock_table


def product(pid, sku, name, category, price, discontinued=False, brand="Holberton"):
    return {
        "id": pid, "sku": sku, "name": name, "description": f"{name} description", "category": category,
        "brand": brand, "supplier_id": "SUP-1", "supplier_name": "Holberton Tools Co.", "unit_price": price,
        "currency": "USD", "discontinued": discontinued, "weight_kg": 1.0, "tags": ["student"],
        "updated_at": "2026-05-22T12:00:00Z",
        "supplier": {"id": "SUP-1", "name": "Holberton Tools Co.", "contact_email": "secret@example.test"},
    }


CATALOG = [
    product(1, "HB-LAP-1001", "Holberton Student Laptop 14", "Laptops", 799.0),
    product(2, "HB-MON-2101", "27 inch Lab Monitor", "Displays", 229.5, brand="LabForge"),
    product(3, "HB-KBD-4101", "Mechanical Keyboard EN", "Accessories", 74.0),
    product(4, "HB-MSE-4201", "Wireless Mouse", "Accessories", 24.99),
    product(5, "HB-SSD-7101", "External SSD 1TB", "Storage", 99.99),
    product(13, "HB-OLD-1301", "Legacy Laptop 13", "Laptops", 499.0, discontinued=True),
]

BRANCHES = [(1, "Riyadh Center", "Riyadh"), (2, "Jeddah Corniche", "Jeddah"), (3, "Dammam Waterfront", "Dammam")]
STOCK = [
    (1, "HB-LAP-1001", 5), (1, "HB-MON-2101", 4), (1, "HB-KBD-4101", 10), (1, "HB-MSE-4201", 1),
    (2, "HB-LAP-1001", 2), (2, "HB-MON-2101", 7), (2, "HB-KBD-4101", 3), (2, "HB-SSD-7101", 4),
    (3, "HB-KBD-4101", 1), (3, "HB-MSE-4201", 8), (3, "HB-SSD-7101", 15), (3, "HB-OLD-1301", 0),
]


class FakeProductApi:
    def __init__(self):
        self.mode = "ok"  # ok | error503 | timeout | connect_timeout | down | badjson
        self.calls: list[httpx.Request] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(request)
        if self.mode == "error503":
            return httpx.Response(503, json={"error": "supplier_unavailable"})
        if self.mode == "timeout":
            raise httpx.ReadTimeout("slow", request=request)
        if self.mode == "connect_timeout":
            raise httpx.ConnectTimeout("no route", request=request)
        if self.mode == "down":
            raise httpx.ConnectError("refused", request=request)
        if self.mode == "badjson":
            return httpx.Response(200, text="<html>")
        path, params = request.url.path, request.url.params
        if path in ("/api/v1/products", "/api/v1/products/search"):
            items = [p for p in CATALOG if params.get("include_discontinued") == "true" or not p["discontinued"]]
            if params.get("category"):
                items = [p for p in items if p["category"].lower() == params["category"].lower()]
            if params.get("q"):
                q = params["q"].lower()
                items = [p for p in items if q in p["name"].lower() or q in p["sku"].lower()]
            limit, offset = int(params.get("limit", 20)), int(params.get("offset", 0))
            return httpx.Response(200, json={"count": len(items), "limit": limit, "offset": offset,
                                             "results": items[offset:offset + limit]})
        if path.startswith("/api/v1/products/"):
            sku = path.rsplit("/", 1)[-1].upper()
            found = next((p for p in CATALOG if p["sku"] == sku), None)
            return httpx.Response(200, json=found) if found else httpx.Response(404, json={"error": "not_found"})
        return httpx.Response(404)


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def fake_api():
    return FakeProductApi()


@pytest.fixture
def engine():
    eng = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    metadata.create_all(eng)
    with eng.begin() as conn:
        conn.execute(insert(branches_table), [{"id": i, "name": n, "location": loc} for i, n, loc in BRANCHES])
        conn.execute(insert(stock_table), [{"branch_id": b, "product_sku": s, "quantity": q} for b, s, q in STOCK])
    return eng


@pytest.fixture
def server(fake_api, engine):
    api = ProductApi("http://products.test", transport=httpx.MockTransport(fake_api.handler))
    return build_server(ProductTools(api), StockTools(StockRepository(engine)))


@pytest.fixture
async def client(server):
    async with Client(server) as c:
        yield c


async def call(client, name, args=None):
    """Call a tool; return (is_error, structured_content). Asserts text == structured JSON."""
    result = await client.call_tool(name, args or {})
    data = result.structured_content
    assert json.loads(result.content[0].text) == data
    return result.is_error, data


def assert_error(is_error, data, code, retryable):
    assert is_error is True
    assert set(data) == {"error"}
    assert set(data["error"]) == {"code", "message", "retryable"}
    assert data["error"]["code"] == code
    assert data["error"]["retryable"] is retryable
    assert data["error"]["message"]
