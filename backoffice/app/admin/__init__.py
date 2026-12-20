"""Admin area: user management only (docs/BACKOFFICE.md). The admin never manages stock."""

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_user
from sqlalchemy import func, select

from ..auth.decorators import admin_required
from ..extensions import db
from ..models import ROLE_USER, Branch, User
from ..services import get_user_service
from ..services.errors import ServiceError, UserNotFoundError
from ..services.messages import ERROR_MESSAGES, message_for
from .forms import ConfirmForm, CreateUserForm, EditUserForm, PasswordForm

bp = Blueprint("admin", __name__, url_prefix="/admin")


def _user_or_404(user_id: int) -> User:
    try:
        return get_user_service().get(user_id)
    except UserNotFoundError:
        abort(404)


def _branch_choices():
    return [(0, "اختر الفرع")] + [(b.id, b.name) for b in get_user_service().branches()]


def _flash_form_errors(form) -> None:
    for errors in form.errors.values():
        for message in errors:
            if isinstance(message, str):
                flash(message, "error")


@bp.get("/")
@admin_required
def dashboard():
    per_branch = db.session.execute(
        select(Branch.name, func.count(User.id))
        .join(User, (User.branch_id == Branch.id) & User.deleted_at.is_(None) & (User.role == ROLE_USER), isouter=True)
        .group_by(Branch.id, Branch.name)
        .order_by(Branch.name)
    ).all()
    deleted = db.session.execute(select(func.count(User.id)).where(User.deleted_at.is_not(None))).scalar_one()
    return render_template("admin/dashboard.html", per_branch=per_branch, deleted=deleted)


@bp.get("/users")
@admin_required
def users():
    show_deleted = request.args.get("show_deleted") == "1"
    return render_template(
        "admin/users.html",
        users=get_user_service().list_users(include_deleted=show_deleted),
        show_deleted=show_deleted,
    )


@bp.route("/users/new", methods=["GET", "POST"])
@admin_required
def create_user():
    form = CreateUserForm()
    form.branch_id.choices = _branch_choices()
    if form.validate_on_submit():
        try:
            user = get_user_service().create_branch_user(form.username.data, form.password.data, form.branch_id.data)
        except ServiceError as exc:
            flash(message_for(exc), "error")
        else:
            flash(f"تم إنشاء المستخدم {user.username} في فرع {user.branch.name}.", "success")
            return redirect(url_for("admin.users"))
    elif form.is_submitted():
        _flash_form_errors(form)
    status = 400 if form.is_submitted() else 200
    return render_template("admin/user_form.html", form=form, user=None), status


@bp.route("/users/<int:user_id>/edit", methods=["GET", "POST"])
@admin_required
def edit_user(user_id: int):
    user = _user_or_404(user_id)
    if not user.is_active:
        flash(ERROR_MESSAGES["USER_DELETED"], "error")
        return redirect(url_for("admin.users", show_deleted=1))

    form = EditUserForm(obj=user if request.method == "GET" else None)
    if user.is_admin:
        del form.branch_id  # the admin never has a branch: the field does not even exist
    else:
        form.branch_id.choices = _branch_choices()

    if form.validate_on_submit():
        branch_id = None if user.is_admin else form.branch_id.data
        try:
            get_user_service().update_user(user.id, form.username.data, branch_id)
        except ServiceError as exc:
            flash(message_for(exc), "error")
        else:
            flash(f"تم حفظ بيانات {user.username}.", "success")
            return redirect(url_for("admin.users"))
    elif form.is_submitted():
        _flash_form_errors(form)
    status = 400 if form.is_submitted() else 200
    return render_template("admin/user_form.html", form=form, user=user), status


@bp.route("/users/<int:user_id>/password", methods=["GET", "POST"])
@admin_required
def change_password(user_id: int):
    user = _user_or_404(user_id)
    form = PasswordForm()
    if form.validate_on_submit():
        try:
            get_user_service().change_password(user.id, form.password.data)
        except ServiceError as exc:
            flash(message_for(exc), "error")
        else:
            if user.id == current_user.id:
                login_user(user)  # keep the admin's own session valid after the change
            flash(f"تم تغيير كلمة مرور {user.username}. أي جلسة مفتوحة له انتهت.", "success")
            return redirect(url_for("admin.users"))
    elif form.is_submitted():
        _flash_form_errors(form)
    status = 400 if form.is_submitted() else 200
    return render_template("admin/password.html", form=form, user=user), status


@bp.route("/users/<int:user_id>/delete", methods=["GET", "POST"])
@admin_required
def delete_user(user_id: int):
    user = _user_or_404(user_id)
    form = ConfirmForm()
    if form.validate_on_submit():
        try:
            get_user_service().soft_delete(current_user, user.id)
        except ServiceError as exc:
            flash(message_for(exc), "error")
        else:
            flash(f"تم حذف {user.username} (حذف ناعم). مخزون فرعه لم يتغير، ويمكن استرجاعه.", "success")
        return redirect(url_for("admin.users"))
    return render_template("admin/delete_confirm.html", form=form, user=user)


@bp.post("/users/<int:user_id>/restore")
@admin_required
def restore_user(user_id: int):
    user = _user_or_404(user_id)
    form = ConfirmForm()
    if form.validate_on_submit():
        try:
            get_user_service().restore(user.id)
        except ServiceError as exc:
            flash(message_for(exc), "error")
        else:
            flash(f"تم استرجاع {user.username}.", "success")
    return redirect(url_for("admin.users", show_deleted=1))
