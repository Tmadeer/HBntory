"""Stock business rules. The only place that changes the `stock` table.

Rules (checked in this order, see docs/DATABASE.md section 4):
1. quantity is a positive integer (bool, float, str, 0 and negatives are refused);
2. the branch exists;
3. the SKU is a non-empty string (normalised: trimmed, upper-case);
4. add only: the product exists in the Product API (404 -> refused) and is not discontinued;
   if the API is unavailable the add is refused (fail closed);
5. withdraw: never calls the Product API (works for discontinued products and during an outage);
   it is refused if the branch has no row for the SKU or not enough quantity.

The database constraints (CHECK quantity >= 0, UNIQUE(branch_id, product_sku), FKs) are the
second line of defence if this layer is bypassed or has a bug.

Branch scoping for logged-in users (ADR-010): routes call the `*_for_user` methods, which take
the branch from the user record and refuse admins and soft-deleted users.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from ..models import Branch, Stock, User, utcnow
from .errors import (
    BranchNotFoundError,
    InsufficientStockError,
    InvalidQuantityError,
    InvalidSKUError,
    ProductDiscontinuedError,
    StockNotFoundError,
    StockPermissionError,
)
from .products_client import ProductsClient, is_discontinued

MAX_SKU_LENGTH = 64


def validate_quantity(quantity: Any) -> int:
    # bool is a subclass of int in Python: True must not count as 1.
    if isinstance(quantity, bool) or not isinstance(quantity, int):
        raise InvalidQuantityError("Quantity must be a whole number.")
    if quantity <= 0:
        raise InvalidQuantityError("Quantity must be greater than zero.")
    return quantity


def normalize_sku(sku: Any) -> str:
    if not isinstance(sku, str) or not sku.strip():
        raise InvalidSKUError("Product SKU is required.")
    normalized = sku.strip().upper()
    if len(normalized) > MAX_SKU_LENGTH:
        raise InvalidSKUError(f"Product SKU must be at most {MAX_SKU_LENGTH} characters.")
    return normalized


class StockService:
    def __init__(self, session: Session, products: ProductsClient):
        self.session = session
        self.products = products

    # --- queries ---------------------------------------------------------------------------

    def get_quantity(self, branch_id: int, product_sku: str) -> int:
        self._require_branch(branch_id)
        sku = normalize_sku(product_sku)
        quantity = self.session.execute(
            select(Stock.quantity).where(Stock.branch_id == branch_id, Stock.product_sku == sku)
        ).scalar_one_or_none()
        return quantity or 0

    def list_branch_stock(self, branch_id: int) -> list[Stock]:
        self._require_branch(branch_id)
        return list(
            self.session.execute(
                select(Stock).where(Stock.branch_id == branch_id).order_by(Stock.product_sku)
            ).scalars()
        )

    # --- commands (by branch id) -----------------------------------------------------------

    def add_stock(self, branch_id: int, product_sku: str, quantity: Any) -> Stock:
        quantity = validate_quantity(quantity)
        self._require_branch(branch_id)
        sku = normalize_sku(product_sku)

        # Raises ProductNotFoundError (404) or ProductAPIUnavailableError (503/timeout/down).
        product = self.products.get_product(sku)
        if is_discontinued(product):
            raise ProductDiscontinuedError(sku)

        try:
            self._atomic_increment(branch_id, sku, quantity)
            self.session.commit()
        except Exception:
            self.session.rollback()
            raise
        return self._get_row(branch_id, sku)

    def withdraw_stock(self, branch_id: int, product_sku: str, quantity: Any) -> Stock:
        quantity = validate_quantity(quantity)
        self._require_branch(branch_id)
        sku = normalize_sku(product_sku)

        # One conditional UPDATE: decrement only if enough is left (safe under concurrency).
        result = self.session.execute(
            update(Stock)
            .where(
                Stock.branch_id == branch_id,
                Stock.product_sku == sku,
                Stock.quantity >= quantity,
            )
            .values(quantity=Stock.quantity - quantity, updated_at=utcnow())
            .execution_options(synchronize_session=False)
        )
        if result.rowcount == 0:
            self.session.rollback()
            available = self.session.execute(
                select(Stock.quantity).where(
                    Stock.branch_id == branch_id, Stock.product_sku == sku
                )
            ).scalar_one_or_none()
            if available is None:
                raise StockNotFoundError(branch_id, sku)
            raise InsufficientStockError(sku, available=available, requested=quantity)
        self.session.commit()
        return self._get_row(branch_id, sku)

    # --- commands for a logged-in user (branch taken from the user, never from the request) -

    def add_stock_for_user(self, user: User, product_sku: str, quantity: Any) -> Stock:
        return self.add_stock(self._branch_of(user), product_sku, quantity)

    def withdraw_stock_for_user(self, user: User, product_sku: str, quantity: Any) -> Stock:
        return self.withdraw_stock(self._branch_of(user), product_sku, quantity)

    def list_stock_for_user(self, user: User) -> list[Stock]:
        return self.list_branch_stock(self._branch_of(user))

    # --- helpers ---------------------------------------------------------------------------

    @staticmethod
    def _branch_of(user: User) -> int:
        if user is None or not user.can_manage_stock:
            raise StockPermissionError(
                "Only active branch users can manage stock (the admin cannot)."
            )
        return user.branch_id

    def _require_branch(self, branch_id: Any) -> Branch:
        if isinstance(branch_id, bool) or not isinstance(branch_id, int):
            raise BranchNotFoundError(branch_id)
        branch = self.session.get(Branch, branch_id)
        if branch is None:
            raise BranchNotFoundError(branch_id)
        return branch

    def _get_row(self, branch_id: int, sku: str) -> Stock:
        row = self.session.execute(
            select(Stock).where(Stock.branch_id == branch_id, Stock.product_sku == sku)
        ).scalar_one()
        self.session.refresh(row)
        return row

    def _atomic_increment(self, branch_id: int, sku: str, quantity: int) -> None:
        """INSERT ... ON CONFLICT (branch_id, product_sku) DO UPDATE quantity = quantity + n."""
        dialect = self.session.get_bind().dialect.name
        if dialect == "postgresql":
            from sqlalchemy.dialects.postgresql import insert
        elif dialect == "sqlite":
            from sqlalchemy.dialects.sqlite import insert
        else:  # pragma: no cover - only PostgreSQL and SQLite are supported (ADR-005)
            raise RuntimeError(f"Unsupported database dialect: {dialect}")

        table = Stock.__table__
        now = utcnow()
        stmt = insert(table).values(
            branch_id=branch_id,
            product_sku=sku,
            quantity=quantity,
            created_at=now,
            updated_at=now,
        )
        stmt = stmt.on_conflict_do_update(
            index_elements=[table.c.branch_id, table.c.product_sku],
            set_={"quantity": table.c.quantity + stmt.excluded.quantity, "updated_at": now},
        )
        self.session.execute(stmt)
