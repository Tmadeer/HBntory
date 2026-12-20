"""Read the Product API catalog once per page and join it with stock rows in memory.

One HTTP request per page (limit=100; the catalog has 40 products), never one per product.
Nothing from the catalog is stored (docs/DECISIONS.md ADR-007). If the API is down or slow,
`available` is False and pages fall back to SKU + quantity only.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .errors import ServiceError
from .messages import API_DOWN_BANNER
from .products_client import ProductsClient, is_discontinued


@dataclass
class Catalog:
    products: dict[str, dict[str, Any]] = field(default_factory=dict)
    available: bool = True
    error: str | None = None

    def get(self, sku: str) -> dict[str, Any] | None:
        return self.products.get(sku.upper())

    def active_products(self) -> list[dict[str, Any]]:
        """Products that can receive stock: not discontinued, sorted by name."""
        return sorted(
            (p for p in self.products.values() if not is_discontinued(p)),
            key=lambda p: (p.get("name") or "", p["sku"]),
        )

    def search(self, query: str, include_discontinued: bool = True) -> list[dict[str, Any]]:
        q = query.strip().lower()
        if not q:
            return []
        return sorted(
            (
                p for p in self.products.values()
                if (include_discontinued or not is_discontinued(p))
                and (q in p["sku"].lower() or q in (p.get("name") or "").lower())
            ),
            key=lambda p: (p.get("name") or "", p["sku"]),
        )


def load_catalog(client: ProductsClient) -> Catalog:
    try:
        items = list(client.iter_all_products(include_discontinued=True))
    except ServiceError:
        return Catalog(available=False, error=API_DOWN_BANNER)
    return Catalog(products={str(p["sku"]).upper(): p for p in items if p.get("sku")})
