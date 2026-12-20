"""Stock rules enforced by the service layer (first line of defence)."""

import pytest
from sqlalchemy import select

from app.models import Stock
from app.services.errors import (
    BranchNotFoundError,
    InsufficientStockError,
    InvalidQuantityError,
    InvalidSKUError,
    ProductAPIUnavailableError,
    ProductDiscontinuedError,
    ProductNotFoundError,
    StockNotFoundError,
    StockPermissionError,
)
from tests.conftest import put_stock

BAD_QUANTITIES = [
    pytest.param(-1, id="negative"),
    pytest.param(-100, id="large-negative"),
    pytest.param(0, id="zero"),
    pytest.param(2.5, id="float"),
    pytest.param(3.0, id="float-whole"),
    pytest.param("3", id="string"),
    pytest.param(None, id="none"),
    pytest.param(True, id="bool"),
]


def stock_rows(session):
    return list(session.execute(select(Stock)).scalars())


# --- quantity -------------------------------------------------------------------------------


@pytest.mark.parametrize("quantity", BAD_QUANTITIES)
def test_add_rejects_invalid_quantity(service, session, branch, fake_api, quantity):
    with pytest.raises(InvalidQuantityError):
        service.add_stock(branch.id, "HB-LAP-1001", quantity)
    assert stock_rows(session) == []
    assert fake_api.calls == []  # rejected before any network call


@pytest.mark.parametrize("quantity", BAD_QUANTITIES)
def test_withdraw_rejects_invalid_quantity(service, session, branch, quantity):
    put_stock(session, branch.id, "HB-LAP-1001", 5)
    with pytest.raises(InvalidQuantityError):
        service.withdraw_stock(branch.id, "HB-LAP-1001", quantity)
    assert service.get_quantity(branch.id, "HB-LAP-1001") == 5


def test_withdraw_more_than_available_is_refused_and_quantity_unchanged(service, session, branch):
    put_stock(session, branch.id, "HB-LAP-1001", 3)
    with pytest.raises(InsufficientStockError) as exc:
        service.withdraw_stock(branch.id, "HB-LAP-1001", 4)
    assert exc.value.available == 3 and exc.value.requested == 4
    assert service.get_quantity(branch.id, "HB-LAP-1001") == 3


def test_withdraw_everything_leaves_zero_not_negative(service, session, branch):
    put_stock(session, branch.id, "HB-LAP-1001", 3)
    row = service.withdraw_stock(branch.id, "HB-LAP-1001", 3)
    assert row.quantity == 0
    with pytest.raises(InsufficientStockError):
        service.withdraw_stock(branch.id, "HB-LAP-1001", 1)


# --- branch ---------------------------------------------------------------------------------


@pytest.mark.parametrize("branch_id", [9999, "1", None])
def test_add_rejects_unknown_branch(service, session, fake_api, branch_id):
    with pytest.raises(BranchNotFoundError):
        service.add_stock(branch_id, "HB-LAP-1001", 1)
    assert stock_rows(session) == []
    assert fake_api.calls == []


def test_withdraw_rejects_unknown_branch(service):
    with pytest.raises(BranchNotFoundError):
        service.withdraw_stock(9999, "HB-LAP-1001", 1)


# --- product (Product API) ------------------------------------------------------------------


def test_add_rejects_product_missing_from_catalog_404(service, session, branch):
    with pytest.raises(ProductNotFoundError) as exc:
        service.add_stock(branch.id, "HB-NOPE-0000", 1)
    assert exc.value.code == "PRODUCT_NOT_FOUND"
    assert stock_rows(session) == []


def test_add_rejects_discontinued_product(service, session, branch):
    with pytest.raises(ProductDiscontinuedError):
        service.add_stock(branch.id, "HB-OLD-1301", 1)
    assert stock_rows(session) == []


def test_add_to_existing_row_of_now_discontinued_product_is_refused(service, session, branch):
    put_stock(session, branch.id, "HB-OLD-1301", 4)
    with pytest.raises(ProductDiscontinuedError):
        service.add_stock(branch.id, "HB-OLD-1301", 1)
    assert service.get_quantity(branch.id, "HB-OLD-1301") == 4


def test_withdraw_of_discontinued_product_is_allowed(service, session, branch):
    put_stock(session, branch.id, "HB-OLD-1301", 4)
    row = service.withdraw_stock(branch.id, "HB-OLD-1301", 3)
    assert row.quantity == 1


@pytest.mark.parametrize(
    "mode, reason",
    [("error503", "service_error"), ("timeout", "timeout"), ("down", "connection")],
)
def test_add_fails_closed_when_product_api_unavailable(service, session, branch, fake_api, mode, reason):
    fake_api.mode = mode
    with pytest.raises(ProductAPIUnavailableError) as exc:
        service.add_stock(branch.id, "HB-LAP-1001", 1)
    assert exc.value.code == "PRODUCT_API_UNAVAILABLE"
    assert exc.value.reason == reason
    assert stock_rows(session) == []
    assert len(fake_api.calls) == 2  # one retry, then give up


def test_add_reports_503_status_code(service, branch, fake_api):
    fake_api.mode = "error503"
    with pytest.raises(ProductAPIUnavailableError) as exc:
        service.add_stock(branch.id, "HB-LAP-1001", 1)
    assert exc.value.status_code == 503


def test_withdraw_works_while_product_api_is_down(service, session, branch, fake_api):
    put_stock(session, branch.id, "HB-LAP-1001", 5)
    fake_api.mode = "down"
    row = service.withdraw_stock(branch.id, "HB-LAP-1001", 2)
    assert row.quantity == 3
    assert fake_api.calls == []  # withdraw never calls the Product API


def test_withdraw_without_stock_row_is_refused(service, branch):
    with pytest.raises(StockNotFoundError):
        service.withdraw_stock(branch.id, "HB-LAP-1001", 1)


# --- SKU ------------------------------------------------------------------------------------


@pytest.mark.parametrize("sku", ["", "   ", None, 1001, "X" * 65])
def test_invalid_sku_is_rejected(service, branch, sku):
    with pytest.raises(InvalidSKUError):
        service.add_stock(branch.id, sku, 1)


def test_sku_is_normalised(service, branch):
    row = service.add_stock(branch.id, "  hb-lap-1001 ", 2)
    assert row.product_sku == "HB-LAP-1001"


# --- happy path -----------------------------------------------------------------------------


def test_add_creates_then_increments_a_single_row(service, session, branch, other_branch):
    service.add_stock(branch.id, "HB-LAP-1001", 2)
    row = service.add_stock(branch.id, "HB-LAP-1001", 3)
    service.add_stock(other_branch.id, "HB-LAP-1001", 7)
    assert row.quantity == 5
    assert len(stock_rows(session)) == 2
    assert service.get_quantity(other_branch.id, "HB-LAP-1001") == 7


def test_list_branch_stock_returns_only_that_branch(service, session, branch, other_branch):
    put_stock(session, branch.id, "HB-LAP-1001", 1)
    put_stock(session, other_branch.id, "HB-MON-2101", 1)
    assert [s.product_sku for s in service.list_branch_stock(branch.id)] == ["HB-LAP-1001"]


# --- who may manage stock -------------------------------------------------------------------


def test_branch_user_works_on_own_branch_only(service, session, branch, other_branch, branch_user):
    service.add_stock_for_user(branch_user, "HB-LAP-1001", 2)
    assert service.get_quantity(branch.id, "HB-LAP-1001") == 2
    assert service.get_quantity(other_branch.id, "HB-LAP-1001") == 0


def test_admin_cannot_manage_stock(service, session, branch, admin_user):
    with pytest.raises(StockPermissionError):
        service.add_stock_for_user(admin_user, "HB-LAP-1001", 1)
    with pytest.raises(StockPermissionError):
        service.list_stock_for_user(admin_user)


def test_soft_deleted_user_cannot_manage_stock(service, session, branch_user):
    branch_user.soft_delete()
    session.commit()
    with pytest.raises(StockPermissionError):
        service.withdraw_stock_for_user(branch_user, "HB-LAP-1001", 1)
