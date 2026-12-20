"""Task 2: authentication, sessions, CSRF and role-based authorization (all server-side)."""

import re

import pytest
from sqlalchemy import select

from app.auth.views import INVALID_LOGIN_MESSAGE
from app.main import PUBLIC_ENDPOINTS
from app.models import Stock
from tests.conftest import CSRF_RE, TEST_PASSWORD, csrf_from, login, post_with_csrf, put_stock


def flashed_error(response) -> bool:
    return INVALID_LOGIN_MESSAGE in response.get_data(as_text=True)


# --- login -------------------------------------------------------------------------------


def test_login_page_has_csrf_token(client):
    response = client.get("/login")
    assert response.status_code == 200
    assert CSRF_RE.search(response.get_data(as_text=True))


def test_admin_login_redirects_to_admin_dashboard(client, admin_user):
    response = login(client, "root", TEST_PASSWORD)
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/admin/")
    assert client.get("/admin/").status_code == 200


def test_branch_user_login_redirects_to_stock_dashboard(client, branch_user):
    response = login(client, "alice", TEST_PASSWORD)
    assert response.headers["Location"].endswith("/stock/")
    assert client.get("/stock/").status_code == 200


def test_username_is_trimmed(client, branch_user):
    assert login(client, "  alice  ", TEST_PASSWORD).status_code == 302


@pytest.mark.parametrize(
    "username, password",
    [("alice", "wrong-password"), ("nobody", TEST_PASSWORD), ("alice", ""), ("", "")],
)
def test_wrong_credentials_are_refused(client, branch_user, username, password):
    response = login(client, username, password)
    assert response.status_code in (200, 401)
    assert client.get("/stock/").status_code == 302  # still anonymous


def test_wrong_password_and_unknown_user_get_the_same_message(client, branch_user):
    wrong_password = login(client, "alice", "wrong-password")
    unknown_user = login(client, "nobody", "wrong-password")
    assert wrong_password.status_code == unknown_user.status_code == 401
    assert flashed_error(wrong_password) and flashed_error(unknown_user)


def test_soft_deleted_user_cannot_log_in_and_gets_the_same_message(client, session, branch_user):
    branch_user.soft_delete()
    session.commit()
    response = login(client, "alice", TEST_PASSWORD)
    assert response.status_code == 401
    assert flashed_error(response)
    assert client.get("/stock/").status_code == 302


def test_user_deleted_while_logged_in_is_rejected_on_next_request(client, session, branch_user):
    login(client, "alice", TEST_PASSWORD)
    assert client.get("/stock/").status_code == 200
    branch_user.soft_delete()
    session.commit()
    response = client.get("/stock/")
    assert response.status_code == 302
    assert "/login" in response.headers["Location"]


def test_open_redirect_via_next_is_ignored(client, branch_user):
    token = csrf_from(client)
    response = client.post(
        "/login?next=https://evil.example/steal",
        data={"username": "alice", "password": TEST_PASSWORD, "csrf_token": token},
    )
    assert response.headers["Location"].endswith("/stock/")


def test_safe_next_is_followed(client, admin_user):
    token = csrf_from(client, "/login?next=/admin/users")
    response = client.post(
        "/login?next=/admin/users",
        data={"username": "root", "password": TEST_PASSWORD, "csrf_token": token},
    )
    assert response.headers["Location"].endswith("/admin/users")


# --- session cookie ------------------------------------------------------------------------


def test_session_cookie_is_httponly_and_samesite(client, branch_user):
    response = login(client, "alice", TEST_PASSWORD)
    cookie = next(h for h in response.headers.getlist("Set-Cookie") if h.startswith("hbntory_session="))
    assert "HttpOnly" in cookie
    assert "SameSite=Lax" in cookie


def test_app_refuses_to_start_without_secret_key():
    from app import create_app
    from app.config import TestConfig

    class NoSecret(TestConfig):
        SECRET_KEY = None

    with pytest.raises(RuntimeError, match="SECRET_KEY"):
        create_app(NoSecret)


def test_app_refuses_the_change_me_secret_key():
    from app import create_app
    from app.config import TestConfig

    class PlaceholderSecret(TestConfig):
        SECRET_KEY = "change-me-secret-key"

    with pytest.raises(RuntimeError, match="change-me"):
        create_app(PlaceholderSecret)


# --- logout --------------------------------------------------------------------------------


def test_logout_ends_the_session(client, branch_user):
    login(client, "alice", TEST_PASSWORD)
    response = post_with_csrf(client, "/logout", {}, "/stock/")
    assert response.status_code == 302
    assert client.get("/stock/").status_code == 302


def test_logout_by_get_is_not_allowed(client, branch_user):
    login(client, "alice", TEST_PASSWORD)
    assert client.get("/logout").status_code == 405
    assert client.get("/stock/").status_code == 200


# --- anonymous visitors ------------------------------------------------------------------


@pytest.mark.parametrize("path", ["/", "/admin/", "/admin/users", "/stock/"])
def test_anonymous_visitor_is_sent_to_login(client, path):
    response = client.get(path)
    assert response.status_code == 302
    assert "/login" in response.headers["Location"]


def test_every_route_is_protected(app, client):
    """Walk the URL map: anything not explicitly public must refuse an anonymous visitor."""
    for rule in app.url_map.iter_rules():
        if rule.endpoint in PUBLIC_ENDPOINTS:
            continue
        path = re.sub(r"<[^>]+>", "1", rule.rule)  # e.g. /admin/users/<int:user_id>/edit
        if "GET" in rule.methods:
            response = client.get(path)
            assert response.status_code == 302 and "/login" in response.headers["Location"], path
        if "POST" in rule.methods:
            # Refused either by CSRF (400) or by the login guard (302): never executed.
            assert client.post(path).status_code in (302, 400), path


def test_every_view_has_a_role_decorator(app):
    for endpoint, view in app.view_functions.items():
        if endpoint in PUBLIC_ENDPOINTS:
            continue
        assert getattr(view, "required_role", None), f"{endpoint} has no role decorator"


# --- roles -------------------------------------------------------------------------------


@pytest.mark.parametrize("path", ["/admin/", "/admin/users"])
def test_branch_user_gets_403_on_admin_pages(client, branch_user, path):
    login(client, "alice", TEST_PASSWORD)
    assert client.get(path).status_code == 403


def test_admin_gets_403_on_stock_pages(client, admin_user):
    login(client, "root", TEST_PASSWORD)
    assert client.get("/stock/").status_code == 403


@pytest.mark.parametrize("operation", ["add", "withdraw"])
def test_admin_gets_403_on_stock_operations(client, session, admin_user, branch, operation):
    put_stock(session, branch.id, "HB-LAP-1001", 5)
    login(client, "root", TEST_PASSWORD)
    response = post_with_csrf(
        client,
        f"/stock/{operation}",
        {"sku": "HB-LAP-1001", "quantity": "1", "branch_id": str(branch.id)},
        "/admin/",
    )
    assert response.status_code == 403
    assert session.execute(select(Stock.quantity)).scalar_one() == 5


def test_branch_user_can_add_to_own_branch(client, session, branch_user, branch):
    login(client, "alice", TEST_PASSWORD)
    response = post_with_csrf(client, "/stock/add", {"sku": "HB-LAP-1001", "quantity": "3"}, "/stock/")
    assert response.status_code == 302
    row = session.execute(select(Stock)).scalar_one()
    assert (row.branch_id, row.product_sku, row.quantity) == (branch.id, "HB-LAP-1001", 3)


def test_branch_id_in_form_or_query_is_ignored_on_add(client, session, branch_user, branch, other_branch):
    login(client, "alice", TEST_PASSWORD)
    token = csrf_from(client, "/stock/")
    client.post(
        f"/stock/add?branch_id={other_branch.id}",
        data={"sku": "HB-LAP-1001", "quantity": "2", "branch_id": str(other_branch.id), "csrf_token": token},
    )
    rows = session.execute(select(Stock)).scalars().all()
    assert [(r.branch_id, r.quantity) for r in rows] == [(branch.id, 2)]


def test_branch_user_cannot_withdraw_from_another_branch(client, session, branch_user, other_branch):
    put_stock(session, other_branch.id, "HB-MON-2101", 9)
    login(client, "alice", TEST_PASSWORD)
    token = csrf_from(client, "/stock/")
    response = client.post(
        f"/stock/withdraw?branch_id={other_branch.id}",
        data={"sku": "HB-MON-2101", "quantity": "4",
              "branch_id": str(other_branch.id), "csrf_token": token},
        follow_redirects=True,
    )
    assert "لا يوجد مخزون لهذا المنتج في فرعك" in response.get_data(as_text=True)
    assert session.execute(
        select(Stock.quantity).where(Stock.branch_id == other_branch.id)
    ).scalar_one() == 9


def test_stock_page_shows_only_own_branch(client, session, branch_user, branch, other_branch):
    put_stock(session, branch.id, "HB-LAP-1001", 1)
    put_stock(session, other_branch.id, "HB-SSD-7101", 1)
    login(client, "alice", TEST_PASSWORD)
    html = client.get("/stock/").get_data(as_text=True)
    assert "HB-LAP-1001" in html and "HB-SSD-7101" not in html


def test_service_errors_are_shown_not_raised(client, session, branch_user):
    login(client, "alice", TEST_PASSWORD)
    token = csrf_from(client, "/stock/")
    response = client.post(
        "/stock/add",
        data={"sku": "HB-OLD-1301", "quantity": "1", "csrf_token": token},
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert "discontinued" in response.get_data(as_text=True)
    assert session.execute(select(Stock)).first() is None


@pytest.mark.parametrize("quantity", ["0", "-2", "1.5", "abc"])
def test_invalid_quantity_from_form_is_refused(client, session, branch_user, quantity):
    login(client, "alice", TEST_PASSWORD)
    post_with_csrf(client, "/stock/add", {"sku": "HB-LAP-1001", "quantity": quantity}, "/stock/")
    assert session.execute(select(Stock)).first() is None


# --- CSRF ----------------------------------------------------------------------------------


def test_login_without_csrf_token_is_refused(client, branch_user):
    response = client.post("/login", data={"username": "alice", "password": TEST_PASSWORD})
    assert response.status_code == 400
    assert client.get("/stock/").status_code == 302


def test_stock_change_without_csrf_token_is_refused(client, session, branch_user):
    login(client, "alice", TEST_PASSWORD)
    response = client.post("/stock/add", data={"sku": "HB-LAP-1001", "quantity": "1"})
    assert response.status_code == 400
    assert session.execute(select(Stock)).first() is None


def test_forged_csrf_token_is_refused(client, session, branch_user):
    login(client, "alice", TEST_PASSWORD)
    response = client.post(
        "/stock/add", data={"sku": "HB-LAP-1001", "quantity": "1", "csrf_token": "forged"}
    )
    assert response.status_code == 400


def test_logout_without_csrf_token_is_refused(client, branch_user):
    login(client, "alice", TEST_PASSWORD)
    assert client.post("/logout").status_code == 400
    assert client.get("/stock/").status_code == 200


# --- headers -------------------------------------------------------------------------------


def test_security_headers(client):
    response = client.get("/login")
    assert response.headers["X-Frame-Options"] == "DENY"
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["Cache-Control"] == "no-store"
