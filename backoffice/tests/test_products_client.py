"""Product API client: status codes, timeouts, pagination, discontinued detection."""

import httpx
import pytest

from app.services.errors import ProductAPIError, ProductAPIUnavailableError, ProductNotFoundError
from app.services.products_client import ProductsClient, is_discontinued


def client_for(handler, retries=1):
    return ProductsClient("http://products.test", retries=retries, transport=httpx.MockTransport(handler))


def test_get_product_ok(products_client):
    assert products_client.get_product("HB-LAP-1001")["name"] == "Holberton Student Laptop 14"


def test_get_product_404(products_client):
    with pytest.raises(ProductNotFoundError):
        products_client.get_product("HB-NOPE-0000")


def test_get_product_returns_discontinued_products(products_client):
    assert is_discontinued(products_client.get_product("HB-OLD-1301"))


def test_503_retries_once_then_unavailable():
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(503)

    with pytest.raises(ProductAPIUnavailableError) as exc:
        client_for(handler).get_product("HB-LAP-1001")
    assert len(calls) == 2 and exc.value.status_code == 503


def test_recovers_when_retry_succeeds():
    responses = iter([httpx.Response(503), httpx.Response(200, json={"sku": "HB-LAP-1001"})])
    assert client_for(lambda r: next(responses)).get_product("HB-LAP-1001")["sku"] == "HB-LAP-1001"


def test_unexpected_status_is_a_clear_error():
    with pytest.raises(ProductAPIError):
        client_for(lambda r: httpx.Response(400, json={})).get_product("HB-LAP-1001")


def test_invalid_json_is_a_clear_error():
    with pytest.raises(ProductAPIError):
        client_for(lambda r: httpx.Response(200, text="<html>")).get_product("HB-LAP-1001")


def test_empty_list_is_not_an_error():
    assert client_for(lambda r: httpx.Response(200, json=[])).list_products() == []


def test_list_accepts_wrapped_payload_and_sends_params():
    seen = {}

    def handler(request):
        seen.update(request.url.params)
        return httpx.Response(200, json={"items": [{"sku": "A"}], "total": 1})

    assert client_for(handler).list_products(limit=500, include_discontinued=True) == [{"sku": "A"}]
    assert seen == {"limit": "100", "offset": "0", "include_discontinued": "true"}


def test_iter_all_products_paginates_with_offset():
    catalog = [{"sku": f"HB-T-{i:04d}"} for i in range(140)]
    offsets = []

    def handler(request):
        offset = int(request.url.params["offset"])
        limit = int(request.url.params["limit"])
        offsets.append(offset)
        return httpx.Response(200, json=catalog[offset : offset + limit])

    assert len(list(client_for(handler).iter_all_products())) == 140
    assert offsets == [0, 100]


@pytest.mark.parametrize(
    "product, expected",
    [
        ({"status": "discontinued"}, True),
        ({"status": "Discontinued"}, True),
        ({"discontinued": True}, True),
        ({"is_discontinued": True}, True),
        ({"is_active": False}, True),
        ({"status": "active"}, False),
        ({"discontinued": False}, False),
        ({}, False),
    ],
)
def test_is_discontinued(product, expected):
    assert is_discontinued(product) is expected
