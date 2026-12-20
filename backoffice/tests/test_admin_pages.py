"""Task 3: admin user management pages."""

import pytest
from sqlalchemy import select

from app.models import ROLE_ADMIN, Stock, User
from tests.conftest import TEST_PASSWORD, csrf_from, login, post_with_csrf, put_stock

NEW_PASSWORD = "brand-new-pass-1"


@pytest.fixture
def root(client, admin_user):
    login(client, "root")
    return client


def text(response) -> str:
    return response.get_data(as_text=True)


def get_user(session, username) -> User:
    session.expire_all()
    return session.execute(select(User).where(User.username == username)).scalar_one()


def create(client, **overrides):
    data = {"username": "bob", "password": NEW_PASSWORD, "confirm": NEW_PASSWORD, "branch_id": "1"}
    data.update(overrides)
    return post_with_csrf(client, "/admin/users/new", data, "/admin/users/new", follow_redirects=True)


# --- list -------------------------------------------------------------------------------------


def test_user_list_columns_and_deleted_filter(root, session, branch_user, branch):
    branch_user.soft_delete()
    session.commit()
    active = text(root.get("/admin/users"))
    assert "تاريخ الإنشاء" in active and "root" in active
    assert "alice" not in active
    every = text(root.get("/admin/users?show_deleted=1"))
    assert "alice" in every and "محذوف" in every and branch.name in every
    assert branch_user.created_at.strftime("%Y-%m-%d") in every


def test_dashboard_counts(root, branch_user, branch):
    html = text(root.get("/admin/"))
    assert branch.name in html and "المستخدمون المحذوفون: 0" in html


# --- create -----------------------------------------------------------------------------------


def test_create_branch_user(root, session, branch, client):
    response = create(root, branch_id=str(branch.id))
    assert "تم إنشاء المستخدم bob" in text(response)
    bob = get_user(session, "bob")
    assert bob.role == "user" and bob.branch_id == branch.id and bob.check_password(NEW_PASSWORD)


def test_role_field_is_ignored_no_second_admin(root, session, branch):
    create(root, username="sneaky", branch_id=str(branch.id), role="admin")
    assert get_user(session, "sneaky").role == "user"
    assert session.execute(select(User).where(User.role == ROLE_ADMIN)).scalars().all()[0].username == "root"


@pytest.mark.parametrize(
    "overrides, message",
    [
        ({"username": "ALICE"}, "اسم المستخدم مستخدم من قبل"),
        ({"username": "a b"}, "من 3 إلى 64 حرفاً"),
        ({"username": "ab"}, "من 3 إلى 64 حرفاً"),
        ({"password": "short", "confirm": "short"}, "8 أحرف على الأقل"),
        ({"confirm": "something-else"}, "كلمتا المرور غير متطابقتين"),
        ({"branch_id": "0"}, "الفرع مطلوب"),
        ({"branch_id": "999"}, "اختر فرعاً من القائمة"),
    ],
)
def test_create_validation(root, session, branch, branch_user, overrides, message):
    data = {"branch_id": str(branch.id), **overrides}
    response = create(root, **data)
    assert message in text(response)
    assert session.execute(select(User).where(User.username == data.get("username", "bob"))).first() is None or overrides.get("username") == "ALICE"
    assert len(session.execute(select(User)).scalars().all()) == 2  # root + alice only


def test_username_taken_by_deleted_user(root, session, branch, branch_user):
    branch_user.soft_delete()
    session.commit()
    assert "اسم المستخدم مستخدم من قبل" in text(create(root, username="alice", branch_id=str(branch.id)))


# --- edit -------------------------------------------------------------------------------------


def test_edit_username_and_branch(root, session, branch_user, other_branch):
    response = post_with_csrf(
        root, f"/admin/users/{branch_user.id}/edit",
        {"username": "alice2", "branch_id": str(other_branch.id)}, f"/admin/users/{branch_user.id}/edit",
        follow_redirects=True,
    )
    assert "تم حفظ بيانات alice2" in text(response)
    user = get_user(session, "alice2")
    assert user.branch_id == other_branch.id


def test_branch_change_applies_to_logged_in_user_immediately(app, client, session, branch_user, branch, other_branch, admin_user):
    alice_client = app.test_client()
    login(alice_client, "alice")
    put_stock(session, other_branch.id, "HB-LAP-1001", 6)
    admin_client = app.test_client()
    login(admin_client, "root")
    post_with_csrf(admin_client, f"/admin/users/{branch_user.id}/edit",
                   {"username": "alice", "branch_id": str(other_branch.id)}, f"/admin/users/{branch_user.id}/edit")
    html = text(alice_client.get("/stock/"))
    assert f"فرع {other_branch.name}" in html and "HB-LAP-1001" in html


def test_edit_admin_has_no_branch_field_and_branch_is_ignored(root, session, admin_user, branch):
    page = text(root.get(f"/admin/users/{admin_user.id}/edit"))
    assert 'name="branch_id"' not in page and 'name="role"' not in page
    post_with_csrf(root, f"/admin/users/{admin_user.id}/edit",
                   {"username": "root", "branch_id": str(branch.id), "role": "user"}, f"/admin/users/{admin_user.id}/edit")
    admin = get_user(session, "root")
    assert admin.role == ROLE_ADMIN and admin.branch_id is None


def test_edit_deleted_user_redirects(root, session, branch_user):
    branch_user.soft_delete()
    session.commit()
    response = root.get(f"/admin/users/{branch_user.id}/edit", follow_redirects=True)
    assert "هذا المستخدم محذوف" in text(response)


def test_unknown_user_is_404(root):
    for path in ["/admin/users/999/edit", "/admin/users/999/password", "/admin/users/999/delete"]:
        response = root.get(path)
        assert response.status_code == 404 and "الصفحة غير موجودة" in text(response)


# --- password ---------------------------------------------------------------------------------


def test_change_password_ends_user_sessions(app, client, session, branch_user, admin_user):
    alice_client = app.test_client()
    login(alice_client, "alice")
    assert alice_client.get("/stock/").status_code == 200

    admin_client = app.test_client()
    login(admin_client, "root")
    response = post_with_csrf(admin_client, f"/admin/users/{branch_user.id}/password",
                              {"password": NEW_PASSWORD, "confirm": NEW_PASSWORD},
                              f"/admin/users/{branch_user.id}/password", follow_redirects=True)
    assert "تم تغيير كلمة مرور alice" in text(response)

    assert alice_client.get("/stock/").status_code == 302  # old session is gone
    fresh = app.test_client()
    assert login(fresh, "alice", TEST_PASSWORD).status_code == 401
    assert login(fresh, "alice", NEW_PASSWORD).status_code == 302


def test_admin_changes_own_password_and_stays_logged_in(root, session, admin_user):
    post_with_csrf(root, f"/admin/users/{admin_user.id}/password",
                   {"password": NEW_PASSWORD, "confirm": NEW_PASSWORD}, f"/admin/users/{admin_user.id}/password")
    assert root.get("/admin/users").status_code == 200
    assert get_user(session, "root").check_password(NEW_PASSWORD)


@pytest.mark.parametrize("data", [{"password": "short", "confirm": "short"}, {"password": NEW_PASSWORD, "confirm": "other-password"}])
def test_change_password_validation(root, session, branch_user, data):
    response = post_with_csrf(root, f"/admin/users/{branch_user.id}/password", data, f"/admin/users/{branch_user.id}/password")
    assert response.status_code == 400
    assert get_user(session, "alice").check_password(TEST_PASSWORD)


# --- delete / restore -------------------------------------------------------------------------


def test_delete_confirmation_page_changes_nothing(root, session, branch_user):
    html = text(root.get(f"/admin/users/{branch_user.id}/delete"))
    assert "نعم، احذف المستخدم" in html and "<script" not in html
    assert get_user(session, "alice").is_active


def test_soft_delete_keeps_stock_and_blocks_login(app, root, session, branch_user, branch):
    put_stock(session, branch.id, "HB-LAP-1001", 7)
    alice_client = app.test_client()
    login(alice_client, "alice")

    response = post_with_csrf(root, f"/admin/users/{branch_user.id}/delete", {}, f"/admin/users/{branch_user.id}/delete",
                              follow_redirects=True)
    assert "تم حذف alice" in text(response)
    alice = get_user(session, "alice")
    assert alice.deleted_at is not None
    assert session.execute(select(Stock.quantity)).scalar_one() == 7  # stock untouched
    assert alice_client.get("/stock/").status_code == 302  # open session ends
    assert login(app.test_client(), "alice").status_code == 401  # cannot log in


def test_delete_without_csrf_is_refused(root, session, branch_user):
    assert root.post(f"/admin/users/{branch_user.id}/delete").status_code == 400
    assert get_user(session, "alice").is_active


def test_admin_cannot_delete_himself(root, session, admin_user):
    assert "لا يمكن حذف حساب الأدمن" in text(root.get(f"/admin/users/{admin_user.id}/delete"))
    response = post_with_csrf(root, f"/admin/users/{admin_user.id}/delete", {}, "/admin/users", follow_redirects=True)
    assert "لا يمكن حذف حساب الأدمن" in text(response)
    assert get_user(session, "root").is_active
    assert root.get("/admin/").status_code == 200


def test_restore_user(app, root, session, branch_user):
    branch_user.soft_delete()
    session.commit()
    response = post_with_csrf(root, f"/admin/users/{branch_user.id}/restore", {}, "/admin/users?show_deleted=1",
                              follow_redirects=True)
    assert "تم استرجاع alice" in text(response)
    assert login(app.test_client(), "alice").status_code == 302


# --- branch users have no admin access --------------------------------------------------------


@pytest.mark.parametrize(
    "method, path",
    [("get", "/admin/users/new"), ("get", "/admin/users/1/edit"), ("get", "/admin/users/1/password"),
     ("get", "/admin/users/1/delete"), ("post", "/admin/users/new"), ("post", "/admin/users/1/delete"),
     ("post", "/admin/users/1/restore")],
)
def test_branch_user_gets_403_on_admin_actions(client, session, branch_user, admin_user, method, path):
    login(client, "alice")
    if method == "get":
        assert client.get(path).status_code == 403
    else:
        token = csrf_from(client, "/stock/")
        assert client.post(path, data={"csrf_token": token, "username": "x", "password": NEW_PASSWORD,
                                       "confirm": NEW_PASSWORD, "branch_id": "1"}).status_code == 403
    assert get_user(session, "root").is_active
    assert len(session.execute(select(User)).scalars().all()) == 2


# --- error pages ------------------------------------------------------------------------------


def test_500_page_is_arabic(app, client):
    app.config["PROPAGATE_EXCEPTIONS"] = False

    @app.get("/boom-test-only")
    def boom():
        raise RuntimeError("boom")

    from app.main import PUBLIC_ENDPOINTS

    PUBLIC_ENDPOINTS.add("boom")
    try:
        response = client.get("/boom-test-only")
    finally:
        PUBLIC_ENDPOINTS.discard("boom")
    assert response.status_code == 500 and "خطأ في الخادم" in text(response)
