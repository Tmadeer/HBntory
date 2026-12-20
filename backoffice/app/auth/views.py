"""Login and logout."""

import hmac
from urllib.parse import urlsplit

from flask import flash, redirect, render_template, request, session, url_for
from flask_login import current_user, login_user, logout_user
from sqlalchemy import select
from werkzeug.security import generate_password_hash

from ..extensions import db, login_manager
from ..models import User
from ..security import verify_password
from . import bp
from .decorators import login_required
from .forms import LoginForm

# The same message for every failure: unknown user, wrong password, soft-deleted account.
# A different message would tell an attacker which usernames exist.
INVALID_LOGIN_MESSAGE = "اسم المستخدم أو كلمة المرور غير صحيحة."

# Checked when the username does not exist, so a failed login takes the same time either way
# (otherwise the response time would reveal which usernames exist).
_DUMMY_HASH = generate_password_hash("timing-equaliser-not-a-password", method="scrypt")


@login_manager.user_loader
def load_user(user_id: str):
    """Runs on every request: reloads the user, so deletion, a branch change or a password
    change applies at once. The session holds "<id>:<fingerprint of the password hash>"."""
    raw_id, _, fingerprint = str(user_id).partition(":")
    try:
        user = db.session.get(User, int(raw_id))
    except (TypeError, ValueError):
        return None
    if user is None or not user.is_active:
        return None  # soft-deleted while logged in -> treated as anonymous -> /login
    if not hmac.compare_digest(fingerprint, user.session_fingerprint):
        return None  # password changed since this session was created
    return user


def home_for(user) -> str:
    return url_for("admin.dashboard") if user.is_admin else url_for("stock.dashboard")


def _safe_next(target: str | None) -> str | None:
    """Only same-site relative paths are accepted as ?next= (no open redirect)."""
    if not target:
        return None
    parts = urlsplit(target)
    if parts.scheme or parts.netloc or not target.startswith("/") or target.startswith("//"):
        return None
    return target


@bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(home_for(current_user))

    form = LoginForm()
    if form.validate_on_submit():
        username = form.username.data.strip()
        user = db.session.execute(select(User).where(User.username == username)).scalar_one_or_none()

        if user is None:
            verify_password(_DUMMY_HASH, form.password.data)
            ok = False
        else:
            ok = verify_password(user.password_hash, form.password.data) and user.is_active

        if ok:
            session.clear()  # drop anything set before authentication
            login_user(user, remember=False)
            session.permanent = True  # PERMANENT_SESSION_LIFETIME (8 h)
            return redirect(_safe_next(request.args.get("next")) or home_for(user))

        flash(INVALID_LOGIN_MESSAGE, "error")
        return render_template("auth/login.html", form=form), 401

    return render_template("auth/login.html", form=form)


@bp.route("/logout", methods=["POST"])
@login_required
def logout():
    logout_user()
    session.clear()
    flash("تم تسجيل الخروج.", "info")
    return redirect(url_for("auth.login"))
