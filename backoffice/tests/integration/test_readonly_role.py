"""The read-only role (db/init + migration 0002) on the real PostgreSQL."""

import psycopg
import pytest

pytestmark = pytest.mark.integration


@pytest.fixture
def ro(pg_session, readonly_conninfo):
    # pg_session: the schema exists (migrations ran) and tables are empty.
    with psycopg.connect(readonly_conninfo, autocommit=True) as conn:
        yield conn


@pytest.mark.parametrize("table", ["branches", "stock"])
def test_can_read_branches_and_stock(ro, table):
    assert ro.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 0


def test_cannot_read_users(ro):
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        ro.execute("SELECT count(*) FROM users")


@pytest.mark.parametrize(
    "statement",
    [
        "INSERT INTO branches (name) VALUES ('hack')",
        "UPDATE stock SET quantity = quantity + 1",
        "DELETE FROM stock",
        "CREATE TABLE hack (id int)",
    ],
)
def test_cannot_write(ro, statement):
    with pytest.raises((psycopg.errors.InsufficientPrivilege, psycopg.errors.ReadOnlySqlTransaction)):
        ro.execute(statement)


def test_write_refused_even_without_read_only_default(ro):
    """Privileges alone (not only default_transaction_read_only) block writes."""
    ro.execute("SET default_transaction_read_only = off")
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        ro.execute("UPDATE stock SET quantity = 0")
