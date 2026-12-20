"""Seed: idempotent, hashed passwords, no secrets in code."""

import pytest
from sqlalchemy import func, select

from app.models import ROLE_ADMIN, Branch, Stock, User
from app.seed import SEED_STOCK, SeedConfigError, run_seed

ENV = {"ADMIN_USERNAME": "admin", "ADMIN_PASSWORD": "admin-pass-123", "DEMO_USER_PASSWORD": "demo-pass-123"}


def count(session, model):
    return session.execute(select(func.count()).select_from(model)).scalar_one()


def test_seed_creates_expected_data(session):
    report = run_seed(session, ENV)
    assert count(session, Branch) == 3
    assert count(session, User) == 4  # 1 admin + 1 user per branch
    assert count(session, Stock) == sum(len(items) for items in SEED_STOCK.values())
    assert report.created["admin"] == 1


def test_seed_is_idempotent(session):
    run_seed(session, ENV)
    snapshot = (count(session, Branch), count(session, User), count(session, Stock))
    report = run_seed(session, ENV)
    assert (count(session, Branch), count(session, User), count(session, Stock)) == snapshot
    assert all(n == 0 for n in report.created.values())


def test_seed_does_not_reset_changed_quantities(session):
    run_seed(session, ENV)
    row = session.execute(select(Stock).where(Stock.product_sku == "HB-LAP-1001")).scalars().first()
    row.quantity = 42
    session.commit()
    run_seed(session, ENV)
    session.refresh(row)
    assert row.quantity == 42


def test_seed_passwords_are_hashed(session):
    run_seed(session, ENV)
    admin = session.execute(select(User).where(User.role == ROLE_ADMIN)).scalar_one()
    assert admin.branch_id is None
    assert admin.password_hash != ENV["ADMIN_PASSWORD"] and admin.check_password(ENV["ADMIN_PASSWORD"])
    for user in session.execute(select(User).where(User.role == "user")).scalars():
        assert user.branch_id is not None
        assert user.password_hash.startswith("scrypt:") and user.check_password(ENV["DEMO_USER_PASSWORD"])


@pytest.mark.parametrize("missing", ["ADMIN_PASSWORD", "DEMO_USER_PASSWORD"])
def test_seed_requires_passwords_from_env(session, missing):
    env = {k: v for k, v in ENV.items() if k != missing}
    with pytest.raises(SeedConfigError):
        run_seed(session, env)
    assert count(session, User) == 0


@pytest.mark.parametrize("name", ["ADMIN_PASSWORD", "DEMO_USER_PASSWORD"])
def test_seed_rejects_the_change_me_placeholder(session, name):
    env = {**ENV, name: "change-me-admin"}
    with pytest.raises(SeedConfigError, match="change-me"):
        run_seed(session, env)
    assert count(session, User) == 0


def test_seed_supports_the_which_branch_question(session):
    run_seed(session, ENV)
    order = {"HB-LAP-1001": 3, "HB-MON-2101": 2, "HB-KBD-4101": 4}
    full = [
        branch.name
        for branch in session.execute(select(Branch)).scalars()
        if all(
            (session.execute(
                select(Stock.quantity).where(Stock.branch_id == branch.id, Stock.product_sku == sku)
            ).scalar_one_or_none() or 0) >= qty
            for sku, qty in order.items()
        )
    ]
    assert full == ["Riyadh Center"]


def test_seed_if_empty_skips_when_data_exists(app, session):
    run_seed(session, ENV)
    result = app.test_cli_runner().invoke(args=["seed", "--if-empty"], env=ENV)
    assert "seed skipped" in result.output


def test_seed_if_empty_runs_on_empty_db(app, session, monkeypatch):
    for key, value in ENV.items():
        monkeypatch.setenv(key, value)
    result = app.test_cli_runner().invoke(args=["seed", "--if-empty"])
    assert "branches  created:  3" in result.output
