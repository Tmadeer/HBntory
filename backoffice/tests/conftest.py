"""Test fixtures: in-memory SQLite and a fake Product API (httpx.MockTransport, no network)."""

from __future__ import annotations

import re

import httpx
import pytest
from flask.testing import FlaskClient

from app import create_app
from app.config import TestConfig
from app.extensions import db as _db
from app.models import ROLE_ADMIN, ROLE_USER, Branch, Stock, User
from app.services.products_client import ProductsClient
from app.services.stock_service import StockService

TEST_PASSWORD = "test-password-123"

def _product(pid, sku, name, category, price, discontinued=False):
    return {"id": pid, "sku": sku, "name": name, "category": category,
            "unit_price": price, "currency": "USD", "discontinued": discontinued}


CATALOG = {
    "HB-LAP-1001": _product(1, "HB-LAP-1001", "Holberton Student Laptop 14", "Laptops", 799.0),
    "HB-MON-2101": _product(2, "HB-MON-2101", "27 inch Lab Monitor", "Monitors", 249.0),
    "HB-KBD-4101": _product(3, "HB-KBD-4101", "Mechanical Keyboard EN", "Peripherals", 89.0),
    "HB-MSE-4201": _product(4, "HB-MSE-4201", "Wireless Mouse", "Peripherals", 29.0),
    "HB-OLD-1301": _product(13, "HB-OLD-1301", "Legacy Laptop 13", "Laptops", 499.0, discontinued=True),
}


class FakeProductAPI:
    """Programmable stand-in for the external Product API."""

    def __init__(self):
        self.catalog = dict(CATALOG)
        self.mode = "ok"  # ok | error503 | timeout | down
        self.calls: list[httpx.Request] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(request)
        if self.mode == "error503":
            return httpx.Response(503, json={"error": "forced error"})
        if self.mode == "timeout":
            raise httpx.ReadTimeout("simulated delay", request=request)
        if self.mode == "down":
            raise httpx.ConnectError("connection refused", request=request)

        path = request.url.path
        prefix = "/api/v1/products/"
        if path.startswith(prefix):
            sku = path[len(prefix):]
            product = self.catalog.get(sku)
            if product is None:
                return httpx.Response(404, json={"error": "not found"})
            return httpx.Response(200, json=product)
        if path == "/api/v1/products":
            items = list(self.catalog.values())  # same envelope as the real API
            return httpx.Response(200, json={"count": len(items), "limit": 20, "offset": 0, "results": items})
        return httpx.Response(404, json={"error": "no route"})


@pytest.fixture
def app():
    app = create_app(TestConfig)
    app.test_client_class = FreshContextClient
    with app.app_context():
        _db.create_all()
        yield app
        _db.session.remove()
        _db.drop_all()


@pytest.fixture
def session(app):
    return _db.session


@pytest.fixture
def fake_api():
    return FakeProductAPI()


@pytest.fixture
def products_client(fake_api):
    client = ProductsClient("http://products.test", transport=httpx.MockTransport(fake_api.handler))
    yield client
    client.close()


@pytest.fixture
def service(session, products_client):
    return StockService(session, products_client)


@pytest.fixture
def branch(session):
    b = Branch(name="Test Branch A", location="Riyadh")
    session.add(b)
    session.commit()
    return b


@pytest.fixture
def other_branch(session):
    b = Branch(name="Test Branch B", location="Jeddah")
    session.add(b)
    session.commit()
    return b


@pytest.fixture
def branch_user(session, branch):
    u = User(username="alice", role=ROLE_USER, branch_id=branch.id)
    u.set_password(TEST_PASSWORD)
    session.add(u)
    session.commit()
    return u


@pytest.fixture
def admin_user(session):
    u = User(username="root", role=ROLE_ADMIN, branch_id=None)
    u.set_password(TEST_PASSWORD)
    session.add(u)
    session.commit()
    return u


def put_stock(session, branch_id: int, sku: str, quantity: int) -> Stock:
    row = Stock(branch_id=branch_id, product_sku=sku, quantity=quantity)
    session.add(row)
    session.commit()
    return row


# --- web client helpers ----------------------------------------------------------------------

CSRF_RE = re.compile(r'name="csrf_token"[^>]*value="([^"]+)"')


class FreshContextClient(FlaskClient):
    """Gives each request its own app context, like a real server.

    The `app` fixture keeps one app context open for the whole test; without this the test
    client would reuse it, so `g` (where Flask-WTF caches the CSRF token) would leak
    between requests.
    """

    def open(self, *args, **kwargs):
        with self.application.app_context():
            return super().open(*args, **kwargs)


@pytest.fixture
def client(app, products_client):
    app.extensions["products_client"] = products_client  # fake Product API, no network
    app.test_client_class = FreshContextClient
    return app.test_client()


def csrf_from(client, path="/login") -> str:
    html = client.get(path).get_data(as_text=True)
    match = CSRF_RE.search(html)
    assert match, f"no CSRF token on {path}"
    return match.group(1)


def login(client, username, password=TEST_PASSWORD):
    token = csrf_from(client)
    return client.post("/login", data={"username": username, "password": password, "csrf_token": token})


def post_with_csrf(client, path, data, token_page, **kwargs):
    return client.post(path, data={**data, "csrf_token": csrf_from(client, token_page)}, **kwargs)
