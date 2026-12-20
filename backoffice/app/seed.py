"""Idempotent demo data: safe to run any number of times.

Each run only creates what is missing (looked up by its unique key). Existing rows are left
as they are: passwords and quantities changed through the Backoffice are not reset.

Passwords come from environment variables (ADMIN_PASSWORD, DEMO_USER_PASSWORD) and are
stored hashed. Nothing secret is written in this file.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import ROLE_ADMIN, ROLE_USER, Branch, Stock, User
from .security import MIN_PASSWORD_LENGTH

SEED_BRANCHES = [
    {"name": "Riyadh Center", "location": "Riyadh"},
    {"name": "Jeddah Corniche", "location": "Jeddah"},
    {"name": "Dammam Waterfront", "location": "Dammam"},
]

# One demo branch user per branch.
SEED_USERS = [
    {"username": "riyadh_user", "branch": "Riyadh Center"},
    {"username": "jeddah_user", "branch": "Jeddah Corniche"},
    {"username": "dammam_user", "branch": "Dammam Waterfront"},
]

# Real catalog SKUs, spread so that "which branch has X, Y and Z?" has interesting answers:
# - 3x HB-LAP-1001 + 2x HB-MON-2101 + 4x HB-KBD-4101 -> only Riyadh Center has all of it
#   (Jeddah Corniche has every product but not enough laptops or keyboards).
# - 2x HB-MSE-4201 + 3x HB-SSD-7101 -> only Dammam Waterfront.
# - HB-KBD-4101 is in all three branches.
SEED_STOCK = {
    "Riyadh Center": {"HB-LAP-1001": 5, "HB-MON-2101": 4, "HB-KBD-4101": 10, "HB-MSE-4201": 1},
    "Jeddah Corniche": {"HB-LAP-1001": 2, "HB-MON-2101": 7, "HB-KBD-4101": 3, "HB-SSD-7101": 4},
    "Dammam Waterfront": {"HB-KBD-4101": 1, "HB-MSE-4201": 8, "HB-SSD-7101": 15},
}


class SeedConfigError(RuntimeError):
    pass


@dataclass
class SeedReport:
    created: dict[str, int] = field(
        default_factory=lambda: {"branches": 0, "admin": 0, "users": 0, "stock": 0}
    )
    existing: dict[str, int] = field(
        default_factory=lambda: {"branches": 0, "admin": 0, "users": 0, "stock": 0}
    )
    notes: list[str] = field(default_factory=list)

    def bump(self, kind: str, was_created: bool) -> None:
        (self.created if was_created else self.existing)[kind] += 1


# Placeholder text from old copies of .env.example. A password containing it is public.
PLACEHOLDER_MARK = "change-me"


def _required_password(env: dict[str, str], name: str) -> str:
    value = env.get(name, "")
    if len(value) < MIN_PASSWORD_LENGTH:
        raise SeedConfigError(
            f"{name} must be set (in .env or the environment) to at least "
            f"{MIN_PASSWORD_LENGTH} characters."
        )
    if PLACEHOLDER_MARK in value.lower():
        raise SeedConfigError(
            f'{name} still contains the "{PLACEHOLDER_MARK}" placeholder. '
            "Put your own password in .env."
        )
    return value


def run_seed(session: Session, env: dict[str, str] | None = None) -> SeedReport:
    env = dict(os.environ) if env is None else env
    report = SeedReport()

    admin_username = env.get("ADMIN_USERNAME", "admin").strip() or "admin"
    admin_password = _required_password(env, "ADMIN_PASSWORD")
    demo_password = _required_password(env, "DEMO_USER_PASSWORD")

    try:
        branches = _seed_branches(session, report)
        _seed_admin(session, report, admin_username, admin_password)
        _seed_users(session, report, branches, demo_password)
        _seed_stock(session, report, branches)
        session.commit()
    except Exception:
        session.rollback()
        raise
    return report


def _seed_branches(session: Session, report: SeedReport) -> dict[str, Branch]:
    branches: dict[str, Branch] = {}
    for data in SEED_BRANCHES:
        branch = session.execute(
            select(Branch).where(Branch.name == data["name"])
        ).scalar_one_or_none()
        report.bump("branches", branch is None)
        if branch is None:
            branch = Branch(name=data["name"], location=data["location"])
            session.add(branch)
        branches[data["name"]] = branch
    session.flush()
    return branches


def _seed_admin(session: Session, report: SeedReport, username: str, password: str) -> None:
    existing_admin = session.execute(
        select(User).where(User.role == ROLE_ADMIN)
    ).scalar_one_or_none()
    if existing_admin is not None:
        report.bump("admin", False)
        if existing_admin.username != username:
            report.notes.append(
                f"An admin already exists ('{existing_admin.username}'); "
                f"'{username}' was not created (only one admin is allowed)."
            )
        return
    if session.execute(select(User).where(User.username == username)).scalar_one_or_none():
        raise SeedConfigError(f"Username '{username}' is already used by a non-admin user.")
    admin = User(username=username, role=ROLE_ADMIN, branch_id=None)
    admin.set_password(password)
    session.add(admin)
    report.bump("admin", True)


def _seed_users(
    session: Session, report: SeedReport, branches: dict[str, Branch], password: str
) -> None:
    for data in SEED_USERS:
        user = session.execute(
            select(User).where(User.username == data["username"])
        ).scalar_one_or_none()
        report.bump("users", user is None)
        if user is None:
            user = User(
                username=data["username"], role=ROLE_USER, branch=branches[data["branch"]]
            )
            user.set_password(password)
            session.add(user)
    session.flush()


def _seed_stock(session: Session, report: SeedReport, branches: dict[str, Branch]) -> None:
    for branch_name, items in SEED_STOCK.items():
        branch = branches[branch_name]
        for sku, quantity in items.items():
            row = session.execute(
                select(Stock).where(Stock.branch_id == branch.id, Stock.product_sku == sku)
            ).scalar_one_or_none()
            report.bump("stock", row is None)
            if row is None:
                session.add(Stock(branch_id=branch.id, product_sku=sku, quantity=quantity))
    session.flush()


@dataclass
class ResetReport:
    users_deleted: list[str] = field(default_factory=list)
    users_restored: list[str] = field(default_factory=list)
    stock_changed: int = 0
    stock_deleted: int = 0


def reset_to_seed(session: Session, env: dict[str, str] | None = None) -> ResetReport:
    """Put the database back to the seed state, for demos (`flask --app wsgi demo-reset`).

    - Users that are not the admin and not a seed user are removed (hard delete). These are
      the accounts created during a demo; this is the only place users are ever removed.
    - Seed users are reactivated (deleted_at cleared) and moved back to their seed branch.
    - Stock of the seed branches is set to SEED_STOCK exactly: other rows are removed.
    - Branches, the admin and every password are left as they are.
    Missing seed rows are created first by run_seed, so this also works on an empty database.
    """
    run_seed(session, env)
    report = ResetReport()
    try:
        branches = {
            b.name: b
            for b in session.execute(
                select(Branch).where(Branch.name.in_([d["name"] for d in SEED_BRANCHES]))
            ).scalars()
        }
        seed_users = {d["username"]: d["branch"] for d in SEED_USERS}
        for user in session.execute(select(User).order_by(User.username)).scalars().all():
            if user.role == ROLE_ADMIN:
                continue
            if user.username not in seed_users:
                report.users_deleted.append(user.username)
                session.delete(user)
                continue
            branch = branches[seed_users[user.username]]
            if user.deleted_at is not None or user.branch_id != branch.id:
                user.deleted_at = None
                user.branch_id = branch.id
                report.users_restored.append(user.username)
        for name, branch in branches.items():
            wanted = SEED_STOCK.get(name, {})
            for row in session.execute(select(Stock).where(Stock.branch_id == branch.id)).scalars().all():
                if row.product_sku not in wanted:
                    session.delete(row)
                    report.stock_deleted += 1
                elif row.quantity != wanted[row.product_sku]:
                    row.quantity = wanted[row.product_sku]
                    report.stock_changed += 1
        session.commit()
    except Exception:
        session.rollback()
        raise
    return report
