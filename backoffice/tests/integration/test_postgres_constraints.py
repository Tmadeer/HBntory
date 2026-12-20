"""DB constraints on the real PostgreSQL (schema built by the Alembic migrations)."""

import pytest
from sqlalchemy.exc import IntegrityError

from app.models import ROLE_ADMIN, ROLE_USER, Branch, Stock, User

pytestmark = pytest.mark.integration


def _branch(session, name="PG Branch"):
    branch = Branch(name=name, location="Test")
    session.add(branch)
    session.commit()
    return branch


def _user(**kwargs):
    user = User(**kwargs)
    user.set_password("integration-pass-1")
    return user


def _assert_rejected(session, obj, constraint_name):
    session.add(obj)
    with pytest.raises(IntegrityError) as exc:
        session.commit()
    session.rollback()
    assert constraint_name in str(exc.value.orig)


def test_negative_quantity_rejected(pg_session):
    branch = _branch(pg_session)
    _assert_rejected(
        pg_session,
        Stock(branch_id=branch.id, product_sku="HB-LAP-1001", quantity=-1),
        "ck_stock_quantity_non_negative",
    )


def test_duplicate_product_in_same_branch_rejected(pg_session):
    branch = _branch(pg_session)
    pg_session.add(Stock(branch_id=branch.id, product_sku="HB-LAP-1001", quantity=1))
    pg_session.commit()
    _assert_rejected(
        pg_session,
        Stock(branch_id=branch.id, product_sku="HB-LAP-1001", quantity=2),
        "uq_stock_branch_id_product_sku",
    )


def test_same_product_in_another_branch_allowed(pg_session):
    first, second = _branch(pg_session, "PG A"), _branch(pg_session, "PG B")
    pg_session.add_all([
        Stock(branch_id=first.id, product_sku="HB-LAP-1001", quantity=1),
        Stock(branch_id=second.id, product_sku="HB-LAP-1001", quantity=1),
    ])
    pg_session.commit()


def test_branch_user_without_branch_rejected(pg_session):
    _assert_rejected(
        pg_session,
        _user(username="pg_nobranch", role=ROLE_USER, branch_id=None),
        "ck_users_role_branch_consistent",
    )


def test_second_admin_rejected(pg_session):
    pg_session.add(_user(username="pg_admin", role=ROLE_ADMIN))
    pg_session.commit()
    _assert_rejected(
        pg_session,
        _user(username="pg_admin_2", role=ROLE_ADMIN),
        "uq_users_single_admin",
    )
