"""Flask CLI commands: `flask --app wsgi seed`, `demo-reset` and `check-seed-skus`."""

import click
from flask import Flask

from .extensions import db
from .seed import SEED_STOCK, SeedConfigError, reset_to_seed, run_seed
from .services import get_products_client
from .services.errors import ServiceError
from .services.products_client import is_discontinued


def _has_data() -> bool:
    from sqlalchemy import func, select

    from .models import Branch, User

    branches = db.session.execute(select(func.count()).select_from(Branch)).scalar_one()
    users = db.session.execute(select(func.count()).select_from(User)).scalar_one()
    return branches + users > 0


def register_cli(app: Flask) -> None:
    @app.cli.command("seed")
    @click.option("--if-empty", is_flag=True, help="Do nothing if the database already has branches or users.")
    def seed_command(if_empty: bool) -> None:
        """Create demo branches, the admin, demo users and demo stock (idempotent)."""
        if if_empty and _has_data():
            click.echo("seed skipped: the database already has data")
            return
        try:
            report = run_seed(db.session)
        except SeedConfigError as exc:
            raise click.ClickException(str(exc)) from exc
        for kind in ("branches", "admin", "users", "stock"):
            click.echo(
                f"{kind:<9} created: {report.created[kind]:>2}   "
                f"already present: {report.existing[kind]:>2}"
            )
        for note in report.notes:
            click.echo(f"note: {note}")

    @app.cli.command("demo-reset")
    @click.option("--yes", is_flag=True, help="Do not ask for confirmation.")
    def demo_reset_command(yes: bool) -> None:
        """Put users and stock back to the seed state (for demos). Asks before it runs."""
        if not yes:
            click.confirm(
                "This removes users created after the seed and resets all seed stock. Continue?",
                abort=True,
            )
        try:
            report = reset_to_seed(db.session)
        except SeedConfigError as exc:
            raise click.ClickException(str(exc)) from exc
        click.echo(f"users removed : {len(report.users_deleted)} {', '.join(report.users_deleted)}".rstrip())
        click.echo(f"users restored: {len(report.users_restored)} {', '.join(report.users_restored)}".rstrip())
        click.echo(f"stock rows set: {report.stock_changed}   stock rows removed: {report.stock_deleted}")
        click.echo("demo-reset done: data is back to the seed state")

    @app.cli.command("check-seed-skus")
    def check_seed_skus_command() -> None:
        """Confirm every seed SKU exists in the Product API and is not discontinued."""
        client = get_products_client()
        skus = sorted({sku for items in SEED_STOCK.values() for sku in items})
        failures = 0
        for sku in skus:
            try:
                product = client.get_product(sku)
            except ServiceError as exc:
                failures += 1
                click.echo(f"{sku}: {exc.code} - {exc.message}")
                continue
            state = "DISCONTINUED" if is_discontinued(product) else "ok"
            failures += state != "ok"
            click.echo(f"{sku}: {state} ({product.get('name', '?')})")
        if failures:
            raise click.ClickException(f"{failures} seed SKU(s) failed the check.")
