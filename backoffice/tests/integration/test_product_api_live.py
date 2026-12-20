"""The ProductsClient and StockService against the real Product API container."""

import httpx
import pytest

from app.models import Branch
from app.services.errors import (
    ProductAPIUnavailableError,
    ProductDiscontinuedError,
    ProductNotFoundError,
)
from app.services.products_client import ProductsClient, is_discontinued
from app.services.stock_service import StockService

pytestmark = pytest.mark.integration


class ForceErrorTransport(httpx.HTTPTransport):
    """Adds force_error=true to every request, so the real API answers 503."""

    def handle_request(self, request):
        request.url = request.url.copy_merge_params({"force_error": "true"})
        return super().handle_request(request)


@pytest.fixture
def live_client(product_api_url):
    client = ProductsClient(product_api_url)
    yield client
    client.close()


def test_unknown_sku_is_404(product_api_url, live_client):
    assert httpx.get(f"{product_api_url}/api/v1/products/HB-NOPE-0000", timeout=5).status_code == 404
    with pytest.raises(ProductNotFoundError):
        live_client.get_product("HB-NOPE-0000")


def test_force_error_is_503(product_api_url):
    raw = httpx.get(f"{product_api_url}/api/v1/products/HB-LAP-1001", params={"force_error": "true"}, timeout=5)
    assert raw.status_code == 503

    client = ProductsClient(product_api_url, transport=ForceErrorTransport())
    try:
        with pytest.raises(ProductAPIUnavailableError) as exc:
            client.get_product("HB-LAP-1001")
    finally:
        client.close()
    assert exc.value.status_code == 503
    assert exc.value.reason == "service_error"


def test_hb_old_1301_is_discontinued(live_client):
    product = live_client.get_product("HB-OLD-1301")
    assert product["discontinued"] is True
    assert is_discontinued(product)
    assert not is_discontinued(live_client.get_product("HB-LAP-1001"))


def test_slow_answer_within_timeout_succeeds_and_short_timeout_fails(product_api_url):
    class DelayTransport(httpx.HTTPTransport):
        def handle_request(self, request):
            request.url = request.url.copy_merge_params({"simulate_delay_ms": "1500"})
            return super().handle_request(request)

    patient = ProductsClient(product_api_url, read_timeout=5, transport=DelayTransport())
    impatient = ProductsClient(product_api_url, read_timeout=0.5, retries=0, transport=DelayTransport())
    try:
        assert patient.get_product("HB-LAP-1001")["sku"] == "HB-LAP-1001"
        with pytest.raises(ProductAPIUnavailableError) as exc:
            impatient.get_product("HB-LAP-1001")
        assert exc.value.reason == "timeout"
    finally:
        patient.close()
        impatient.close()


def test_pagination_reaches_the_whole_catalog(product_api_url, live_client):
    total = httpx.get(f"{product_api_url}/health", timeout=5).json()["products"]
    assert len(list(live_client.iter_all_products(include_discontinued=True))) == total
    visible = list(live_client.iter_all_products())
    assert all(not p["discontinued"] for p in visible)


def test_stock_service_rules_against_live_api(pg_session, live_client):
    branch = Branch(name="Live Branch", location="Test")
    pg_session.add(branch)
    pg_session.commit()
    service = StockService(pg_session, live_client)

    assert service.add_stock(branch.id, "HB-LAP-1001", 3).quantity == 3
    with pytest.raises(ProductNotFoundError):
        service.add_stock(branch.id, "HB-NOPE-0000", 1)
    with pytest.raises(ProductDiscontinuedError):
        service.add_stock(branch.id, "HB-OLD-1301", 1)
    assert service.withdraw_stock(branch.id, "HB-LAP-1001", 3).quantity == 0
