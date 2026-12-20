"""HTTP client for the external, read-only Product API.

Behaviour (docs/ARCHITECTURE.md section 7):
- 404                      -> ProductNotFoundError
- 5xx (e.g. 503 when force_error=true), timeout, connection refused
                           -> ProductAPIUnavailableError (after one retry)
- 200 with an empty list   -> [] (a valid answer, not an error)
- anything else unexpected -> ProductAPIError
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any
from urllib.parse import quote

import httpx

from .errors import ProductAPIError, ProductAPIUnavailableError, ProductNotFoundError

PRODUCTS_PATH = "/api/v1/products"
MAX_PAGE_SIZE = 100  # the API caps `limit` at 100 (default page size is 20)


def is_discontinued(product: dict[str, Any]) -> bool:
    """True when the catalog marks the product as discontinued.

    The real API (hbntory-products-api 08497b1) uses `"discontinued": true|false`.
    The other forms (status == "discontinued", is_discontinued, is_active: false) are
    accepted defensively in case the catalog format changes.
    """
    status = product.get("status")
    if isinstance(status, str) and status.strip().lower() == "discontinued":
        return True
    if product.get("discontinued") is True or product.get("is_discontinued") is True:
        return True
    if product.get("is_active") is False:
        return True
    return False


def _unwrap_product(body: Any) -> dict[str, Any]:
    if isinstance(body, dict):
        for key in ("product", "data"):
            inner = body.get(key)
            if isinstance(inner, dict):
                return inner
        return body
    raise ProductAPIError("Unexpected product payload from the Product API.")


def _unwrap_list(body: Any) -> list[dict[str, Any]]:
    if isinstance(body, list):
        return body
    if isinstance(body, dict):
        for key in ("items", "products", "data", "results"):
            inner = body.get(key)
            if isinstance(inner, list):
                return inner
    raise ProductAPIError("Unexpected product list payload from the Product API.")


class ProductsClient:
    def __init__(
        self,
        base_url: str,
        connect_timeout: float = 2.0,
        read_timeout: float = 5.0,
        retries: int = 1,
        transport: httpx.BaseTransport | None = None,
    ):
        self.retries = max(0, retries)
        self._http = httpx.Client(
            base_url=base_url.rstrip("/"),
            timeout=httpx.Timeout(read_timeout, connect=connect_timeout),
            headers={"Accept": "application/json"},
            transport=transport,
        )

    @classmethod
    def from_config(cls, config) -> ProductsClient:
        return cls(
            base_url=config["PRODUCT_API_URL"],
            connect_timeout=config["PRODUCT_API_CONNECT_TIMEOUT_S"],
            read_timeout=config["PRODUCT_API_READ_TIMEOUT_S"],
            retries=config.get("PRODUCT_API_RETRIES", 1),
        )

    def close(self) -> None:
        self._http.close()

    # --- public API ------------------------------------------------------------------------

    def get_product(self, sku: str) -> dict[str, Any]:
        """Return one product by SKU, discontinued products included."""
        response = self._get(f"{PRODUCTS_PATH}/{quote(sku, safe='')}")
        if response.status_code == 404:
            raise ProductNotFoundError(sku)
        return _unwrap_product(self._json(response))

    def list_products(
        self, limit: int = MAX_PAGE_SIZE, offset: int = 0, include_discontinued: bool = False
    ) -> list[dict[str, Any]]:
        params: dict[str, Any] = {"limit": min(max(1, limit), MAX_PAGE_SIZE), "offset": offset}
        if include_discontinued:
            params["include_discontinued"] = "true"
        return _unwrap_list(self._json(self._get(PRODUCTS_PATH, params=params)))

    def iter_all_products(self, include_discontinued: bool = False) -> Iterator[dict[str, Any]]:
        """Walk every page with offset pagination (the default page is only 20 items)."""
        offset = 0
        while True:
            page = self.list_products(
                limit=MAX_PAGE_SIZE, offset=offset, include_discontinued=include_discontinued
            )
            yield from page
            if len(page) < MAX_PAGE_SIZE:
                return
            offset += MAX_PAGE_SIZE

    # --- internals -------------------------------------------------------------------------

    def _get(self, path: str, params: dict[str, Any] | None = None) -> httpx.Response:
        attempts = self.retries + 1
        for attempt in range(1, attempts + 1):
            last = attempt == attempts
            try:
                response = self._http.get(path, params=params)
            except httpx.TimeoutException:
                if last:
                    raise ProductAPIUnavailableError("timeout") from None
                continue
            except httpx.TransportError:
                if last:
                    raise ProductAPIUnavailableError("connection") from None
                continue
            if response.status_code >= 500:
                if last:
                    raise ProductAPIUnavailableError(
                        "service_error", status_code=response.status_code
                    )
                continue
            return response
        raise AssertionError("unreachable")  # pragma: no cover

    @staticmethod
    def _json(response: httpx.Response) -> Any:
        if response.status_code != 200:
            raise ProductAPIError(
                f"Unexpected response from the Product API (HTTP {response.status_code})."
            )
        try:
            return response.json()
        except ValueError:
            raise ProductAPIError("The Product API returned invalid JSON.") from None
