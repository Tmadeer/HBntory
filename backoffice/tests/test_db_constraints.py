"""Database constraints (second line of defence): they hold even if the service is bypassed."""

import pytest
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models import ROLE_ADMIN, ROLE_USER, Branch, Stock, User
from tests.conftest import TEST_PASSWORD, put_stock


def make_user(**kwargs) -> User:
    user = User(**kwargs)
    user.set_password(TEST_PASSWORD)
    return user


def assert_integrity_error(session, obj):
    session.add(obj)
    with pytest.raises(IntegrityError):
        session.commit()
    session.rollback()


def test_negative_quantity_is_rejected_by_db(session, branch):
    assert_integrity_error(session, Stock(branch_id=branch.id, product_sku="HB-LAP-1001", quantity=-1))


def test_raw_update_to_negative_quantity_is_rejected_by_db(session, branch):
    put_stock(session, branch.id, "HB-LAP-1001", 1)
    with pytest.raises(IntegrityError):
        session.execute(text("UPDATE stock SET quantity = quantity - 5"))
        session.commit()
    session.rollback()


def test_duplicate_branch_sku_is_rejected_by_db(session, branch):
    put_stock(session, branch.id, "HB-LAP-1001", 1)
    assert_integrity_error(session, Stock(branch_id=branch.id, product_sku="HB-LAP-1001", quantity=2))


def test_stock_requires_existing_branch(session):
    assert_integrity_error(session, Stock(branch_id=4242, product_sku="HB-LAP-1001", quantity=1))


def test_branch_user_must_have_a_branch(session):
    assert_integrity_error(session, make_user(username="nobranch", role=ROLE_USER, branch_id=None))


def test_admin_must_not_have_a_branch(session, branch):
    assert_integrity_error(session, make_user(username="admin2", role=ROLE_ADMIN, branch_id=branch.id))


def test_only_one_admin_allowed(session, admin_user):
    assert_integrity_error(session, make_user(username="second_admin", role=ROLE_ADMIN))


def test_unknown_role_is_rejected(session, branch):
    assert_integrity_error(session, make_user(username="x", role="manager", branch_id=branch.id))


def test_username_is_unique(session, branch, branch_user):
    assert_integrity_error(session, make_user(username="alice", role=ROLE_USER, branch_id=branch.id))


def test_branch_with_users_cannot_be_hard_deleted(session, branch, branch_user):
    session.delete(branch)
    with pytest.raises(IntegrityError):
        session.commit()
    session.rollback()


def test_soft_delete_keeps_the_row(session, branch_user):
    branch_user.soft_delete()
    session.commit()
    reloaded = session.get(User, branch_user.id)
    assert reloaded is not None and reloaded.deleted_at is not None
    assert reloaded.is_active is False


def test_password_is_stored_hashed(session, branch_user):
    assert branch_user.password_hash != TEST_PASSWORD
    assert branch_user.password_hash.startswith("scrypt:")
    assert branch_user.check_password(TEST_PASSWORD)
    assert not branch_user.check_password("wrong-password")


def test_timestamps_are_set(session, branch):
    assert branch.created_at is not None and branch.updated_at is not None


def test_stock_table_has_no_product_metadata_columns(app):
    columns = {c["name"] for c in inspect(db.engine).get_columns("stock")}
    assert columns == {"id", "branch_id", "product_sku", "quantity", "created_at", "updated_at"}
