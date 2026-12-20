"""Task 3: branch-user stock pages (view, query, add, withdraw), with the Product API up and down."""

import pytest
from sqlalchemy import select

from app.models import Stock
from tests.conftest import login, post_with_csrf, put_stock


@pytest.fixture
def alice(client, branch_user):
    login(client, "alice")
    return client


def qty(session, branch_id, sku):
    return session.execute(
        select(Stock.quantity).where(Stock.branch_id == branch_id, Stock.product_sku == sku)
    ).scalar_one_or_none()


def text(response) -> str:
    return response.get_data(as_text=True)


def catalog_calls(fake_api):
    return [c for c in fake_api.calls if c.url.path == "/api/v1/products"]


# --- view -------------------------------------------------------------------------------------


def test_branch_name_in_header_and_title(alice, branch):
    html = text(alice.get("/stock/"))
    assert f'data-testid="scope">فرع {branch.name}<' in html
    assert f"<title>مخزون الفرع | فرع {branch.name} | HBntory</title>" in html


def test_dashboard_joins_stock_with_catalog_in_one_request(alice, session, branch, fake_api):
    put_stock(session, branch.id, "HB-LAP-1001", 5)
    put_stock(session, branch.id, "HB-MSE-4201", 2)
    fake_api.calls.clear()
    html = text(alice.get("/stock/"))
    assert "Holberton Student Laptop 14" in html and "Laptops" in html and "799.00 USD" in html
    assert "Wireless Mouse" in html
    assert len(catalog_calls(fake_api)) == 1
    assert catalog_calls(fake_api)[0].url.params["limit"] == "100"
    assert catalog_calls(fake_api)[0].url.params["include_discontinued"] == "true"
    assert not [c for c in fake_api.calls if c.url.path.startswith("/api/v1/products/")]


def test_dashboard_lists_only_products_in_stock_of_own_branch(alice, session, branch, other_branch):
    put_stock(session, branch.id, "HB-LAP-1001", 3)
    put_stock(session, branch.id, "HB-MON-2101", 0)
    put_stock(session, other_branch.id, "HB-KBD-4101", 7)
    html = text(alice.get("/stock/"))
    assert "HB-LAP-1001" in html
    assert "HB-MON-2101" not in html  # quantity 0
    assert "HB-KBD-4101" not in html  # other branch
    assert "1 منتج نفدت كميته" in html


def test_discontinued_stock_is_marked(alice, session, branch):
    put_stock(session, branch.id, "HB-OLD-1301", 2)
    assert "متوقف" in text(alice.get("/stock/"))


@pytest.mark.parametrize("mode", ["error503", "timeout", "down"])
def test_dashboard_works_when_api_is_down(alice, session, branch, fake_api, mode):
    put_stock(session, branch.id, "HB-LAP-1001", 5)
    fake_api.mode = mode
    response = alice.get("/stock/")
    html = text(response)
    assert response.status_code == 200
    assert 'data-testid="api-down"' in html
    assert "HB-LAP-1001" in html and ">5<" in html
    assert "Holberton Student Laptop 14" not in html


# --- query ------------------------------------------------------------------------------------


def test_query_by_sku(alice, session, branch):
    put_stock(session, branch.id, "HB-LAP-1001", 4)
    html = text(alice.get("/stock/query?q=hb-lap"))
    assert "HB-LAP-1001" in html and ">4<" in html


def test_query_by_name_shows_zero_when_not_in_branch(alice, session, branch, other_branch):
    put_stock(session, other_branch.id, "HB-MSE-4201", 9)  # other branch: must not leak
    html = text(alice.get("/stock/query?q=mouse"))
    assert "HB-MSE-4201" in html and "Wireless Mouse" in html
    assert "0 (غير متوفر في فرعك)" in html
    assert ">9<" not in html


def test_query_without_text_shows_only_the_form(alice, fake_api):
    fake_api.calls.clear()
    response = alice.get("/stock/query")
    assert response.status_code == 200 and "النتائج" not in text(response)
    assert fake_api.calls == []


def test_query_no_results(alice):
    assert "لا توجد نتائج" in text(alice.get("/stock/query?q=zzz-nothing"))


def test_query_when_api_down_falls_back_to_sku(alice, session, branch, fake_api):
    put_stock(session, branch.id, "HB-LAP-1001", 4)
    fake_api.mode = "error503"
    html = text(alice.get("/stock/query?q=LAP"))
    assert "HB-LAP-1001" in html and ">4<" in html
    assert "البحث بالاسم غير متاح" in html
    assert "لا توجد نتائج" in text(alice.get("/stock/query?q=Laptop"))


# --- add --------------------------------------------------------------------------------------


def test_add_page_lists_active_catalog_products_only(alice):
    html = text(alice.get("/stock/add"))
    assert 'value="HB-LAP-1001"' in html and 'value="HB-MSE-4201"' in html
    assert 'value="HB-OLD-1301"' not in html


def test_add_page_search_filters_the_list(alice):
    html = text(alice.get("/stock/add?q=keyboard"))
    assert 'value="HB-KBD-4101"' in html and 'value="HB-LAP-1001"' not in html


def test_add_success(alice, session, branch):
    response = post_with_csrf(alice, "/stock/add", {"sku": "HB-LAP-1001", "quantity": "3"}, "/stock/add",
                              follow_redirects=True)
    assert "تمت إضافة 3 من HB-LAP-1001" in text(response)
    assert qty(session, branch.id, "HB-LAP-1001") == 3


@pytest.mark.parametrize("quantity", ["0", "-1", "2.5", "abc", ""])
def test_add_invalid_quantity(alice, session, quantity):
    response = post_with_csrf(alice, "/stock/add", {"sku": "HB-LAP-1001", "quantity": quantity}, "/stock/add")
    assert response.status_code == 400
    assert "الكمية يجب أن تكون عدداً صحيحاً أكبر من صفر" in text(response)
    assert session.execute(select(Stock)).first() is None


def test_add_unknown_product(alice, session):
    response = post_with_csrf(alice, "/stock/add", {"sku": "HB-NOPE-0000", "quantity": "1"}, "/stock/add",
                              follow_redirects=True)
    assert "المنتج غير موجود في الكتالوج" in text(response)
    assert session.execute(select(Stock)).first() is None


def test_add_discontinued_product(alice, session):
    response = post_with_csrf(alice, "/stock/add", {"sku": "HB-OLD-1301", "quantity": "1"}, "/stock/add",
                              follow_redirects=True)
    assert "هذا المنتج متوقف" in text(response)
    assert session.execute(select(Stock)).first() is None


def test_add_refused_when_api_down(alice, session, fake_api):
    token_page = alice.get("/stock/add")
    assert token_page.status_code == 200
    fake_api.mode = "error503"
    html = text(alice.get("/stock/add"))
    assert "الإضافة غير متاحة الآن" in html and 'name="sku"' not in html
    response = post_with_csrf(alice, "/stock/add", {"sku": "HB-LAP-1001", "quantity": "1"}, "/stock/",
                              follow_redirects=True)
    assert "كتالوج المنتجات غير متاح حالياً" in text(response)
    assert session.execute(select(Stock)).first() is None


# --- withdraw ---------------------------------------------------------------------------------


def test_withdraw_page_lists_only_own_branch_stock(alice, session, branch, other_branch):
    put_stock(session, branch.id, "HB-LAP-1001", 5)
    put_stock(session, branch.id, "HB-MON-2101", 0)
    put_stock(session, other_branch.id, "HB-KBD-4101", 9)
    html = text(alice.get("/stock/withdraw"))
    assert 'value="HB-LAP-1001"' in html and "المتوفر: 5" in html
    assert 'value="HB-MON-2101"' not in html and 'value="HB-KBD-4101"' not in html


def test_withdraw_success(alice, session, branch):
    put_stock(session, branch.id, "HB-LAP-1001", 5)
    response = post_with_csrf(alice, "/stock/withdraw", {"sku": "HB-LAP-1001", "quantity": "2"}, "/stock/withdraw",
                              follow_redirects=True)
    assert "تم سحب 2 من HB-LAP-1001" in text(response)
    assert qty(session, branch.id, "HB-LAP-1001") == 3


def test_withdraw_more_than_available(alice, session, branch):
    put_stock(session, branch.id, "HB-LAP-1001", 2)
    response = post_with_csrf(alice, "/stock/withdraw", {"sku": "HB-LAP-1001", "quantity": "3"}, "/stock/withdraw",
                              follow_redirects=True)
    assert "المتوفر 2، والمطلوب 3" in text(response)
    assert qty(session, branch.id, "HB-LAP-1001") == 2


@pytest.mark.parametrize("quantity", ["0", "-3", "1.5", "x"])
def test_withdraw_invalid_quantity(alice, session, branch, quantity):
    put_stock(session, branch.id, "HB-LAP-1001", 2)
    response = post_with_csrf(alice, "/stock/withdraw", {"sku": "HB-LAP-1001", "quantity": quantity}, "/stock/withdraw")
    assert response.status_code == 400
    assert qty(session, branch.id, "HB-LAP-1001") == 2


def test_withdraw_from_another_branch_is_impossible(alice, session, branch, other_branch):
    put_stock(session, other_branch.id, "HB-KBD-4101", 9)
    response = post_with_csrf(
        alice, f"/stock/withdraw?branch_id={other_branch.id}",
        {"sku": "HB-KBD-4101", "quantity": "1", "branch_id": str(other_branch.id)}, "/stock/",
        follow_redirects=True,
    )
    assert "لا يوجد مخزون لهذا المنتج في فرعك" in text(response)
    assert qty(session, other_branch.id, "HB-KBD-4101") == 9


def test_withdraw_works_when_api_down(alice, session, branch, fake_api):
    put_stock(session, branch.id, "HB-LAP-1001", 5)
    fake_api.mode = "error503"
    page = alice.get("/stock/withdraw")
    assert page.status_code == 200 and 'data-testid="api-down"' in text(page)
    assert 'value="HB-LAP-1001"' in text(page)
    response = post_with_csrf(alice, "/stock/withdraw", {"sku": "HB-LAP-1001", "quantity": "5"}, "/stock/",
                              follow_redirects=True)
    assert "تم سحب 5" in text(response)
    assert qty(session, branch.id, "HB-LAP-1001") == 0


def test_withdraw_discontinued_product_allowed(alice, session, branch):
    put_stock(session, branch.id, "HB-OLD-1301", 3)
    post_with_csrf(alice, "/stock/withdraw", {"sku": "HB-OLD-1301", "quantity": "1"}, "/stock/withdraw")
    assert qty(session, branch.id, "HB-OLD-1301") == 2


# --- admin has no stock -----------------------------------------------------------------------


@pytest.mark.parametrize("path", ["/stock/", "/stock/query?q=x", "/stock/add", "/stock/withdraw"])
def test_admin_gets_403_on_every_stock_page(client, admin_user, path):
    login(client, "root")
    assert client.get(path).status_code == 403
