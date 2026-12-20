"""Role guards. Every Backoffice route carries exactly one of these (docs/AUTH.md).

They run on the server for every request: hiding a link in a template is not security.
- not logged in (or soft-deleted since login) -> redirect to /login
- logged in with the wrong role               -> 403
"""

from functools import wraps

from flask import abort
from flask_login import current_user

from ..extensions import login_manager


def _guard(predicate):
    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if not current_user.is_authenticated:
                return login_manager.unauthorized()
            if not predicate(current_user):
                abort(403)
            return view(*args, **kwargs)

        wrapped.required_role = predicate.__name__
        return wrapped

    return decorator


def _any_user(user) -> bool:
    return user.is_active


def _admin(user) -> bool:
    return user.is_active and user.is_admin


def _branch_user(user) -> bool:
    # Active, role 'user', attached to a branch: the only accounts allowed to touch stock.
    return user.can_manage_stock


login_required = _guard(_any_user)
admin_required = _guard(_admin)
user_required = _guard(_branch_user)
