"""UserService rules (the admin's user management), without HTTP."""

import pytest
from sqlalchemy import select

from app.models import ROLE_ADMIN, Stock, User
from app.services.errors import (
    AdminProtectedError,
    BranchNotFoundError,
    InvalidPasswordError,
    InvalidUsernameError,
    UserDeletedError,
    UsernameTakenError,
    UserNotDeletedError,
    UserNotFoundError,
)
from app.services.user_service import UserService
from tests.conftest import put_stock

PASSWORD = "good-password-1"


@pytest.fixture
def users(session):
    return UserService(session)


def test_create_branch_user(users, branch):
    user = users.create_branch_user("  bob  ", PASSWORD, branch.id)
    assert (user.username, user.role, user.branch_id) == ("bob", "user", branch.id)
    assert user.password_hash.startswith("scrypt:")


@pytest.mark.parametrize("username", ["", "ab", "has space", "x" * 65, None, "عربي"])
def test_invalid_username(users, branch, username):
    with pytest.raises(InvalidUsernameError):
        users.create_branch_user(username, PASSWORD, branch.id)


def test_username_unique_case_insensitive(users, branch, branch_user):
    with pytest.raises(UsernameTakenError):
        users.create_branch_user("ALICE", PASSWORD, branch.id)


def test_weak_password(users, branch):
    with pytest.raises(InvalidPasswordError):
        users.create_branch_user("bob", "short", branch.id)


@pytest.mark.parametrize("branch_id", [None, 999, "1"])
def test_branch_required(users, branch_id):
    with pytest.raises(BranchNotFoundError):
        users.create_branch_user("bob", PASSWORD, branch_id)


def test_admin_cannot_get_a_branch(users, admin_user, branch):
    with pytest.raises(AdminProtectedError):
        users.update_user(admin_user.id, "root", branch.id)
    assert users.get(admin_user.id).branch_id is None


def test_update_keeps_role(users, branch_user, other_branch):
    user = users.update_user(branch_user.id, "alice", other_branch.id)
    assert user.role == "user" and user.branch_id == other_branch.id


def test_admin_cannot_be_deleted(users, admin_user):
    with pytest.raises(AdminProtectedError):
        users.soft_delete(admin_user, admin_user.id)
    assert users.get(admin_user.id).is_active


def test_soft_delete_keeps_row_and_stock(users, session, admin_user, branch_user, branch):
    put_stock(session, branch.id, "HB-LAP-1001", 4)
    users.soft_delete(admin_user, branch_user.id)
    assert users.get(branch_user.id).deleted_at is not None
    assert session.execute(select(Stock.quantity)).scalar_one() == 4
    with pytest.raises(UserDeletedError):
        users.soft_delete(admin_user, branch_user.id)
    with pytest.raises(UserDeletedError):
        users.update_user(branch_user.id, "alice", branch.id)
    with pytest.raises(UserDeletedError):
        users.change_password(branch_user.id, PASSWORD)


def test_restore(users, admin_user, branch_user):
    with pytest.raises(UserNotDeletedError):
        users.restore(branch_user.id)
    users.soft_delete(admin_user, branch_user.id)
    assert users.restore(branch_user.id).is_active


def test_list_users_filter(users, admin_user, branch_user):
    users.soft_delete(admin_user, branch_user.id)
    assert [u.username for u in users.list_users()] == ["root"]
    assert {u.username for u in users.list_users(include_deleted=True)} == {"root", "alice"}


def test_unknown_user(users):
    with pytest.raises(UserNotFoundError):
        users.get(999)


def test_no_method_creates_an_admin(users, session, admin_user, branch):
    users.create_branch_user("bob", PASSWORD, branch.id)
    assert session.execute(select(User).where(User.role == ROLE_ADMIN)).scalars().all() == [admin_user]
    assert not any(name.startswith("create_admin") for name in dir(UserService))
