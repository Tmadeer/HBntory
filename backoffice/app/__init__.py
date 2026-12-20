"""HBntory Backoffice: Flask application factory."""

from flask import Flask, render_template
from flask_wtf.csrf import CSRFError

from .config import Config
from .extensions import csrf, db, login_manager, migrate
from .services.products_client import ProductsClient


def create_app(config_object: type | None = None) -> Flask:
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_object(config_object or Config)
    secret = app.config.get("SECRET_KEY") or ""
    if not secret or "change-me" in secret.lower():
        raise RuntimeError(
            "SECRET_KEY is not set (or is still a change-me placeholder). Put a random value in .env "
            '(python -c "import secrets; print(secrets.token_hex(32))").'
        )

    db.init_app(app)
    migrate.init_app(app, db, render_as_batch=True)
    csrf.init_app(app)
    login_manager.init_app(app)

    from . import models  # noqa: F401  (register models with SQLAlchemy and Alembic)

    app.extensions["products_client"] = ProductsClient.from_config(app.config)

    from . import admin, auth, main, stock

    app.register_blueprint(main.bp)
    app.register_blueprint(auth.bp)
    app.register_blueprint(admin.bp)
    app.register_blueprint(stock.bp)

    @app.get("/health")
    def health():
        return {"status": "ok", "service": "backoffice"}

    @app.errorhandler(403)
    def forbidden(_error):
        return render_template("errors/403.html"), 403

    @app.errorhandler(404)
    def not_found(_error):
        return render_template("errors/404.html"), 404

    @app.errorhandler(500)
    def server_error(_error):
        db.session.rollback()
        return render_template("errors/500.html"), 500

    @app.context_processor
    def page_scope():
        """'الأدمن' or 'فرع <name>': shown in the header and in every page title."""
        from flask_login import current_user

        if not current_user.is_authenticated:
            return {"scope": ""}
        return {"scope": "الأدمن" if current_user.is_admin else f"فرع {current_user.branch.name}"}

    @app.errorhandler(CSRFError)
    def csrf_error(error):
        return render_template("errors/400.html", reason=error.description), 400

    from .cli import register_cli

    register_cli(app)
    return app
