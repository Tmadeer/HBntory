"""grant SELECT on branches and stock to the read-only role (PostgreSQL only)

The role itself is created by db/init/01-readonly-role.sh when the database volume is
first created. It must never read `users` (docs/DECISIONS.md ADR-004), so the grant is
table by table instead of ALTER DEFAULT PRIVILEGES. No-op on SQLite or if the role is absent.

Revision ID: 0002
Revises: 0001
"""
import os
import re

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

READONLY_TABLES = "branches, stock"


def _readonly_role() -> str:
    role = os.environ.get("DB_READONLY_USER", "hbntory_readonly")
    if not re.fullmatch(r"[a-z_][a-z0-9_]{0,62}", role):
        raise ValueError(f"Invalid DB_READONLY_USER: {role!r}")
    return role


def _run_if_role_exists(statement: str) -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    role = _readonly_role()
    op.execute(
        f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{role}') THEN
                EXECUTE format('{statement}', '{role}');
            END IF;
        END
        $$;
        """
    )


def upgrade():
    _run_if_role_exists(f"GRANT SELECT ON TABLE {READONLY_TABLES} TO %I")


def downgrade():
    _run_if_role_exists(f"REVOKE SELECT ON TABLE {READONLY_TABLES} FROM %I")
