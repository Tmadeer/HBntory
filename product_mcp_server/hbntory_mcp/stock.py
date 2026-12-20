"""Stock tools: read-only, fixed parameterised queries on `branches` and `stock` only.

The database login (hbntory_readonly) has SELECT on these two tables and nothing else, and its
sessions are read-only by default. `users` is not even declared here.
The order-matching arithmetic (find_branches_for_order) is done in Python, not by the LLM.
"""

from __future__ import annotations

from collections import defaultdict
from itertools import combinations
from typing import Any

import anyio
from sqlalchemy import Column, Integer, MetaData, String, Table, create_engine, func, select
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError

from . import errors
from .products import normalize_sku
from .schemas import (
    Allocation,
    Branch,
    BranchList,
    BranchOption,
    BranchQuantity,
    BranchStock,
    ItemCoverage,
    LowStockResult,
    MultiBranchPlan,
    OrderItem,
    OrderPlan,
    ProductAvailability,
    StockItem,
)

metadata = MetaData()
branches_table = Table(
    "branches", metadata,
    Column("id", Integer, primary_key=True),
    Column("name", String(100)),
    Column("location", String(200)),
)
stock_table = Table(
    "stock", metadata,
    Column("id", Integer, primary_key=True),
    Column("branch_id", Integer),
    Column("product_sku", String(64)),
    Column("quantity", Integer),
)

MAX_ORDER_ITEMS = 20
MAX_ITEM_QUANTITY = 100_000
MAX_BRANCHES_FOR_SEARCH = 12  # exhaustive search over branch combinations stays tiny


def make_engine(database_url: str, connect_timeout: int = 3) -> Engine:
    connect_args = {"connect_timeout": connect_timeout} if database_url.startswith("postgresql") else {}
    return create_engine(database_url, pool_pre_ping=True, pool_size=5, connect_args=connect_args)


def _branch(row: Any) -> Branch:
    return Branch(branch_id=row.id, name=row.name, location=row.location)


class StockRepository:
    """Synchronous SQLAlchemy Core queries; called from async tools through a worker thread."""

    def __init__(self, engine: Engine):
        self.engine = engine

    def _rows(self, statement) -> list[Any]:
        try:
            with self.engine.connect() as conn:
                return list(conn.execute(statement))
        except SQLAlchemyError:
            raise errors.database_unavailable() from None

    def branches(self) -> list[Branch]:
        rows = self._rows(select(branches_table).order_by(branches_table.c.name))
        return [_branch(r) for r in rows]

    def stock_of_branch(self, branch_id: int) -> list[StockItem]:
        rows = self._rows(
            select(stock_table.c.product_sku, stock_table.c.quantity)
            .where(stock_table.c.branch_id == branch_id, stock_table.c.quantity > 0)
            .order_by(stock_table.c.product_sku)
        )
        return [StockItem(sku=r.product_sku, quantity=r.quantity) for r in rows]

    def low_stock_of_branch(self, branch_id: int, threshold: int) -> list[StockItem]:
        rows = self._rows(
            select(stock_table.c.product_sku, stock_table.c.quantity)
            .where(stock_table.c.branch_id == branch_id, stock_table.c.quantity > 0, stock_table.c.quantity < threshold)
            .order_by(stock_table.c.quantity, stock_table.c.product_sku)
        )
        return [StockItem(sku=r.product_sku, quantity=r.quantity) for r in rows]

    def quantities_for(self, skus: list[str]) -> list[Any]:
        """(branch id, name, location, sku, quantity) for the given SKUs, quantity > 0."""
        return self._rows(
            select(branches_table.c.id, branches_table.c.name, branches_table.c.location,
                   stock_table.c.product_sku, stock_table.c.quantity)
            .join(stock_table, stock_table.c.branch_id == branches_table.c.id)
            .where(func.upper(stock_table.c.product_sku).in_(skus), stock_table.c.quantity > 0)
        )


def _validate_order(items: Any) -> dict[str, int]:
    if not isinstance(items, list) or not items:
        raise errors.invalid_input("items must be a non-empty list of {sku, quantity}.")
    if len(items) > MAX_ORDER_ITEMS:
        raise errors.invalid_input(f"An order can have at most {MAX_ORDER_ITEMS} different items.")
    wanted: dict[str, int] = defaultdict(int)
    for item in items:
        raw = item.model_dump() if isinstance(item, OrderItem) else item
        if not isinstance(raw, dict):
            raise errors.invalid_input("each item must be an object {sku, quantity}.")
        quantity = raw.get("quantity")
        if isinstance(quantity, bool) or not isinstance(quantity, int) or not 1 <= quantity <= MAX_ITEM_QUANTITY:
            raise errors.invalid_input(
                f"quantity for '{raw.get('sku')}' must be a whole number between 1 and {MAX_ITEM_QUANTITY}."
            )
        wanted[normalize_sku(raw.get("sku"))] += quantity  # duplicates are merged
    return dict(wanted)


def _option(branch: Branch, have: dict[str, int], wanted: dict[str, int]) -> BranchOption:
    items = [
        ItemCoverage(sku=sku, requested=qty, available=have.get(sku, 0), missing=max(0, qty - have.get(sku, 0)))
        for sku, qty in wanted.items()
    ]
    missing = sum(i.missing for i in items)
    return BranchOption(branch=branch, covers_all=missing == 0, items=items, missing_units=missing)


def _combined_missing(combo: tuple[int, ...], stock: dict[int, dict[str, int]], wanted: dict[str, int]) -> int:
    return sum(max(0, qty - sum(stock[b].get(sku, 0) for b in combo)) for sku, qty in wanted.items())


def _allocate(combo, stock, wanted, branches) -> list[Allocation]:
    """Take each SKU from the branches of the plan, largest stock first."""
    plan: list[Allocation] = []
    for sku, qty in wanted.items():
        remaining = qty
        for b in sorted(combo, key=lambda b: (-stock[b].get(sku, 0), branches[b].name)):
            take = min(remaining, stock[b].get(sku, 0))
            if take > 0:
                plan.append(Allocation(branch=branches[b], sku=sku, quantity=take))
                remaining -= take
            if remaining == 0:
                break
    return plan


def plan_order(wanted: dict[str, int], rows: list[Any], all_branches: list[Branch]) -> OrderPlan:
    """Pure function: compute single-branch options, the fewest-branches plan and shortfalls."""
    branches = {b.branch_id: b for b in all_branches}
    stock: dict[int, dict[str, int]] = {b.branch_id: {} for b in all_branches}
    for r in rows:
        stock.setdefault(r.id, {})[r.product_sku.upper()] = r.quantity
        branches.setdefault(r.id, Branch(branch_id=r.id, name=r.name, location=r.location))

    options = sorted(
        (_option(branches[b], stock[b], wanted) for b in branches),
        key=lambda o: (o.missing_units, -sum(1 for i in o.items if i.missing == 0), o.branch.name),
    )
    full = [o for o in options if o.covers_all]

    totals = {sku: sum(s.get(sku, 0) for s in stock.values()) for sku in wanted}
    unavailable = [
        ItemCoverage(sku=sku, requested=qty, available=totals[sku], missing=qty - totals[sku])
        for sku, qty in wanted.items() if totals[sku] < qty
    ]
    requested = [OrderItem(sku=sku, quantity=qty) for sku, qty in wanted.items()]

    multi: MultiBranchPlan | None = None
    if not full:
        # Only branches holding at least one requested SKU are useful.
        useful = sorted((b for b in stock if any(stock[b].get(s, 0) for s in wanted)), key=lambda b: branches[b].name)
        useful = useful[:MAX_BRANCHES_FOR_SEARCH]
        best = None
        for size in range(2, len(useful) + 1):
            for combo in combinations(useful, size):
                missing = _combined_missing(combo, stock, wanted)
                key = (missing, size)
                if best is None or key < best[0]:
                    best = (key, combo)
            if best is not None and best[0][0] == 0:
                break  # smallest number of branches that covers everything
        if best is None and useful:
            best = ((_combined_missing(tuple(useful), stock, wanted), len(useful)), tuple(useful))
        if best is not None:
            combo = best[1]
            multi = MultiBranchPlan(
                branch_count=len(combo),
                branches=[branches[b] for b in combo],
                allocation=_allocate(combo, stock, wanted, branches),
                complete=best[0][0] == 0,
            )

    summary = _summary_text(full, multi, unavailable, wanted)
    return OrderPlan(
        requested=requested,
        single_branch_available=bool(full),
        single_branch_options=full,
        multi_branch_plan=multi,
        closest_branches=[] if full else options[:3],
        unavailable_items=unavailable,
        summary=summary,
    )


def _summary_text(full, multi, unavailable, wanted) -> str:
    if full:
        names = ", ".join(o.branch.name for o in full)
        return f"These branches have the whole order: {names}."
    parts = ["No single branch has the whole order."]
    if multi and multi.complete:
        names = " + ".join(b.name for b in multi.branches)
        parts.append(f"The order can be completed by visiting {multi.branch_count} branches: {names} (see allocation).")
    elif multi:
        parts.append("Even all branches together cannot complete the order.")
    if unavailable:
        short = "; ".join(f"{i.sku}: {i.available} of {i.requested} available in total" for i in unavailable)
        parts.append(f"Not enough stock anywhere for: {short}.")
    if not multi and not unavailable:
        parts.append("None of the requested products is in stock.")
    return " ".join(parts)


class StockTools:
    def __init__(self, repo: StockRepository):
        self.repo = repo

    async def list_branches(self) -> BranchList:
        branches = await anyio.to_thread.run_sync(self.repo.branches)
        return BranchList(count=len(branches), branches=branches)

    async def _resolve_branch(self, branch: Any) -> Branch:
        if isinstance(branch, bool) or branch is None or (isinstance(branch, str) and not branch.strip()):
            raise errors.invalid_input("branch is required: a branch id (e.g. 1) or name (e.g. 'Riyadh Center').")
        branches = await anyio.to_thread.run_sync(self.repo.branches)
        text = str(branch).strip()
        if text.isdigit():
            match = [b for b in branches if b.branch_id == int(text)]
        else:
            match = [b for b in branches if b.name.lower() == text.lower()]
            if not match:  # unique partial match, e.g. "riyadh"
                partial = [b for b in branches if text.lower() in b.name.lower()]
                match = partial if len(partial) == 1 else []
        if not match:
            names = ", ".join(f"{b.name} (id {b.branch_id})" for b in branches) or "none"
            raise errors.ToolFailure(
                errors.ErrorCode.BRANCH_NOT_FOUND,
                f"No branch matches '{text}'. Existing branches: {names}.",
            )
        return match[0]

    async def get_stock_by_branch(self, branch: str) -> BranchStock:
        found = await self._resolve_branch(branch)
        items = await anyio.to_thread.run_sync(self.repo.stock_of_branch, found.branch_id)
        return BranchStock(branch=found, count=len(items), items=items)

    async def get_low_stock(self, branch: str, threshold: int = 3) -> LowStockResult:
        if isinstance(threshold, bool) or not isinstance(threshold, int) or not 1 <= threshold <= 100:
            raise errors.invalid_input("threshold must be a whole number from 1 to 100.")
        found = await self._resolve_branch(branch)
        items = await anyio.to_thread.run_sync(self.repo.low_stock_of_branch, found.branch_id, threshold)
        return LowStockResult(branch=found, threshold=threshold, count=len(items), items=items)

    async def find_branches_with_product(self, sku: str) -> ProductAvailability:
        sku = normalize_sku(sku)
        rows = await anyio.to_thread.run_sync(self.repo.quantities_for, [sku])
        branches = sorted(
            (BranchQuantity(branch_id=r.id, name=r.name, location=r.location, quantity=r.quantity) for r in rows),
            key=lambda b: (-b.quantity, b.name),
        )
        return ProductAvailability(
            sku=sku, total_quantity=sum(b.quantity for b in branches), branch_count=len(branches), branches=branches
        )

    async def find_branches_for_order(self, items: list[OrderItem]) -> OrderPlan:
        wanted = _validate_order(items)
        rows = await anyio.to_thread.run_sync(self.repo.quantities_for, list(wanted))
        all_branches = await anyio.to_thread.run_sync(self.repo.branches)
        return plan_order(wanted, rows, all_branches)
