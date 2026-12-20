"""Product tools, backed by the external read-only Product API.

Only whitelisted query parameters are ever sent (category, q, include_discontinued, limit,
offset): the simulation switches force_error / simulate_delay_ms can never be reached through
the tools. Supplier contact data and other fields the AI does not need are dropped.
"""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import quote

import httpx

from . import errors
from .schemas import ProductDetails, ProductList, ProductSearchResult, ProductSummary

SKU_RE = re.compile(r"^[A-Z0-9]+(?:-[A-Z0-9]+)+$")  # HB-LAP-1001 (digits-only ids are refused)
MAX_LIMIT = 100
MAX_QUERY_LENGTH = 64
SEARCH_RESULT_LIMIT = 20


IRREGULAR_PLURALS = {"mice": "mouse", "keyboards": "keyboard", "batteries": "battery", "accessories": "accessory"}


def _word_forms(word: str) -> set[str]:
    """The word plus simple singular forms, so "mice", "laptops", "cables" find the catalog names."""
    forms = {word}
    if word in IRREGULAR_PLURALS:
        forms.add(IRREGULAR_PLURALS[word])
    if len(word) > 3 and word.endswith("ies"):
        forms.add(word[:-3] + "y")
    elif len(word) > 3 and word.endswith("es"):
        forms.update({word[:-2], word[:-1]})
    elif len(word) > 3 and word.endswith("s"):
        forms.add(word[:-1])
    return forms


def normalize_sku(sku: Any) -> str:
    if not isinstance(sku, str) or not sku.strip():
        raise errors.invalid_input("sku is required, e.g. 'HB-LAP-1001'.")
    value = sku.strip().upper()
    if len(value) > 64 or not SKU_RE.match(value):
        raise errors.invalid_input(
            f"'{sku}' is not a valid SKU (expected a code like 'HB-LAP-1001'). "
            "If the customer gave a product name, call search_products first."
        )
    return value


def _clean_text(value: Any, name: str, required: bool = False) -> str | None:
    if value is None or (isinstance(value, str) and not value.strip()):
        if required:
            raise errors.invalid_input(f"{name} is required.")
        return None
    if not isinstance(value, str):
        raise errors.invalid_input(f"{name} must be text.")
    value = value.strip()
    if len(value) > MAX_QUERY_LENGTH:
        raise errors.invalid_input(f"{name} must be at most {MAX_QUERY_LENGTH} characters.")
    return value


def _summary(raw: dict[str, Any]) -> ProductSummary:
    return ProductSummary(
        sku=raw["sku"],
        name=raw.get("name") or raw["sku"],
        category=raw.get("category"),
        brand=raw.get("brand"),
        unit_price=raw.get("unit_price"),
        currency=raw.get("currency"),
        discontinued=bool(raw.get("discontinued", False)),
    )


def _details(raw: dict[str, Any]) -> ProductDetails:
    return ProductDetails(
        **_summary(raw).model_dump(),
        description=raw.get("description"),
        supplier_name=raw.get("supplier_name") or (raw.get("supplier") or {}).get("name"),
        tags=list(raw.get("tags") or []),
        weight_kg=raw.get("weight_kg"),
        updated_at=raw.get("updated_at"),
    )


class ProductApi:
    """Async client for the Product API with timeouts and error mapping."""

    def __init__(
        self,
        base_url: str,
        connect_timeout: float = 2.0,
        read_timeout: float = 5.0,
        retries: int = 1,
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        self.connect_timeout = connect_timeout
        self.read_timeout = read_timeout
        self.retries = max(0, retries)
        self._http = httpx.AsyncClient(
            base_url=base_url.rstrip("/"),
            timeout=httpx.Timeout(read_timeout, connect=connect_timeout),
            headers={"Accept": "application/json"},
            transport=transport,
        )

    async def aclose(self) -> None:
        await self._http.aclose()

    async def get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        attempts = self.retries + 1
        for attempt in range(1, attempts + 1):
            last = attempt == attempts
            try:
                response = await self._http.get(path, params=params)
            except httpx.ConnectTimeout:
                # Could not even connect (container stopped, host unreachable): the API is down, not slow.
                raise errors.api_unavailable(f"no connection within {self.connect_timeout:g} s") from None
            except httpx.TimeoutException:
                # Connected but no answer in time. Not retried: the agent would wait twice as long.
                raise errors.api_timeout(self.read_timeout) from None
            except httpx.TransportError:
                if last:
                    raise errors.api_unavailable("connection refused or network error") from None
                continue
            if response.status_code >= 500:
                if last:
                    raise errors.api_unavailable(f"HTTP {response.status_code}")
                continue
            if response.status_code == 404:
                return None
            if response.status_code != 200:
                raise errors.api_unavailable(f"unexpected HTTP {response.status_code}")
            try:
                return response.json()
            except ValueError:
                raise errors.api_unavailable("invalid JSON in the response") from None
        raise AssertionError("unreachable")  # pragma: no cover

    async def page(self, path: str, params: dict[str, Any]) -> dict[str, Any]:
        body = await self.get(path, params)
        if not isinstance(body, dict) or not isinstance(body.get("results"), list):
            raise errors.api_unavailable("unexpected list format")
        return body

    async def all_products(self, include_discontinued: bool) -> list[dict[str, Any]]:
        products: list[dict[str, Any]] = []
        offset = 0
        while True:
            body = await self.page("/api/v1/products", {
                "limit": MAX_LIMIT, "offset": offset, "include_discontinued": str(include_discontinued).lower(),
            })
            products.extend(body["results"])
            offset += MAX_LIMIT
            if offset >= int(body.get("count", 0)) or not body["results"]:
                return products


class ProductTools:
    def __init__(self, api: ProductApi):
        self.api = api

    async def list_products(
        self,
        category: str | None = None,
        query: str | None = None,
        include_discontinued: bool = False,
        limit: int = 20,
        offset: int = 0,
    ) -> ProductList:
        category = _clean_text(category, "category")
        query = _clean_text(query, "query")
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= MAX_LIMIT:
            raise errors.invalid_input(f"limit must be an integer between 1 and {MAX_LIMIT}.")
        if isinstance(offset, bool) or not isinstance(offset, int) or offset < 0:
            raise errors.invalid_input("offset must be an integer >= 0.")

        params: dict[str, Any] = {
            "limit": limit, "offset": offset, "include_discontinued": str(bool(include_discontinued)).lower(),
        }
        if category:
            params["category"] = category
        if query:
            params["q"] = query
        body = await self.api.page("/api/v1/products", params)
        count = int(body.get("count", len(body["results"])))
        next_offset = offset + limit if offset + limit < count else None
        return ProductList(
            count=count, limit=limit, offset=offset, has_more=next_offset is not None, next_offset=next_offset,
            products=[_summary(p) for p in body["results"]],
        )

    async def get_product(self, sku: str) -> ProductDetails:
        sku = normalize_sku(sku)
        raw = await self.api.get(f"/api/v1/products/{quote(sku, safe='')}")
        if raw is None:
            raise errors.product_not_found(sku)
        if not isinstance(raw, dict) or "sku" not in raw:
            raise errors.api_unavailable("unexpected product format")
        return _details(raw)

    async def search_products(self, query: str, include_discontinued: bool = False) -> ProductSearchResult:
        query = _clean_text(query, "query", required=True)
        q = query.lower()
        catalog = await self.api.all_products(include_discontinued=include_discontinued)

        def rank(p: dict[str, Any]) -> int | None:
            sku = str(p.get("sku", "")).lower()
            name = str(p.get("name", "")).lower()
            category = str(p.get("category", "")).lower()
            brand = str(p.get("brand", "")).lower()
            tags = " ".join(str(t).lower() for t in p.get("tags") or [])
            if sku == q:
                return 0
            if q in sku:
                return 1
            if q in name:
                return 2
            if q == category:
                return 3
            if q in category or q in brand or q in tags:
                return 4
            # every word (or its singular form) appears somewhere: "lab monitor 27", "wireless mice"
            haystack = f"{sku} {name} {category} {brand} {tags}"
            words = q.split()
            if all(any(form in haystack for form in _word_forms(word)) for word in words):
                return 5
            return None

        ranked = sorted(
            ((r, p) for p in catalog if (r := rank(p)) is not None),
            key=lambda item: (item[0], str(item[1].get("name", ""))),
        )
        products = [_summary(p) for _, p in ranked[:SEARCH_RESULT_LIMIT]]
        return ProductSearchResult(query=query, count=len(products), products=products)
