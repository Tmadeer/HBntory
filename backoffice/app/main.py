"""Root route and site-wide request hooks."""

from flask import Blueprint, redirect, request, url_for
from flask_login import current_user

from .auth.decorators import login_required
from .auth.views import home_for
from .extensions import login_manager

bp = Blueprint("main", __name__)

# Endpoints reachable without a session. Everything else needs a login (defence in depth:
# each view also has its own role decorator).
PUBLIC_ENDPOINTS = {"auth.login", "health", "static"}


@bp.get("/")
@login_required
def index():
    return redirect(home_for(current_user))


@bp.before_app_request
def require_login_everywhere():
    if request.endpoint is None or request.endpoint in PUBLIC_ENDPOINTS:
        return None
    if not current_user.is_authenticated:
        return login_manager.unauthorized()
    return None


@bp.after_app_request
def security_headers(response):
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "same-origin")
    if request.endpoint not in {"static", "health"}:
        response.headers.setdefault("Cache-Control", "no-store")
    return response
