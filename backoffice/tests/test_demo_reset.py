"""demo-reset puts users and stock back to the seed state, and nothing else."""

from sqlalchemy import select

from app.models import ROLE_USER, Branch, Stock, User
from app.seed import SEED_STOCK, reset_to_seed, run_seed

ENV = {"ADMIN_USERNAME": "admin", "ADMIN_PASSWORD": "admin-pass-123", "DEMO_USER_PASSWORD": "demo-pass-123"}


def stock_state(session):
    rows = session.execute(select(Stock, Branch.name).join(Branch)).all()
    state = {}
    for stock, name in rows:
        state.setdefault(name, {})[stock.product_sku] = stock.quantity
    return state


def branch(session, name):
    return session.execute(select(Branch).where(Branch.name == name)).scalar_one()


def user(session, username):
    return session.execute(select(User).where(User.username == username)).scalar_one_or_none()


def test_reset_restores_users_and_stock(session):
    run_seed(session, ENV)
    riyadh, jeddah = branch(session, "Riyadh Center"), branch(session, "Jeddah Corniche")
    # What a demo does: add stock, a new product, a new user, soft-delete and move a seed user.
    session.execute(select(Stock).where(Stock.branch_id == riyadh.id)).scalars().first().quantity = 99
    session.add(Stock(branch_id=riyadh.id, product_sku="HB-SSD-7101", quantity=6))
    demo = User(username="demo_user", role=ROLE_USER, branch_id=jeddah.id)
    demo.set_password("demo-user-pass")
    session.add(demo)
    seed_user = user(session, "dammam_user")
    seed_user.soft_delete()
    seed_user.branch_id = riyadh.id
    session.commit()

    report = reset_to_seed(session, ENV)

    assert stock_state(session) == SEED_STOCK
    assert user(session, "demo_user") is None
    assert report.users_deleted == ["demo_user"]
    dammam = user(session, "dammam_user")
    assert dammam.deleted_at is None and dammam.branch.name == "Dammam Waterfront"
    assert report.users_restored == ["dammam_user"]
    assert report.stock_deleted == 1 and report.stock_changed == 1


def test_reset_keeps_admin_branches_and_passwords(session):
    run_seed(session, ENV)
    admin = session.execute(select(User).where(User.role == "admin")).scalar_one()
    riyadh_user = user(session, "riyadh_user")
    riyadh_user.set_password("changed-in-the-demo")
    session.commit()
    branches_before = {b.name for b in session.execute(select(Branch)).scalars()}

    reset_to_seed(session, ENV)

    assert session.get(User, admin.id) is not None
    assert {b.name for b in session.execute(select(Branch)).scalars()} == branches_before
    assert user(session, "riyadh_user").check_password("changed-in-the-demo")


def test_reset_on_seed_state_changes_nothing(session):
    run_seed(session, ENV)
    report = reset_to_seed(session, ENV)
    assert report.users_deleted == [] and report.users_restored == []
    assert report.stock_changed == 0 and report.stock_deleted == 0


def test_cli_asks_before_it_runs(app, session):
    run_seed(session, ENV)
    runner = app.test_cli_runner()
    result = runner.invoke(args=["demo-reset"], input="n\n")
    assert result.exit_code != 0 and "Aborted" in result.output
