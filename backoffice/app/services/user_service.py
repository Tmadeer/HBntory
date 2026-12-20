"""User management rules for the admin (docs/BACKOFFICE.md). The only place that changes `users`.

- The admin creates branch users only (role 'user', branch required). There is no way to
  create a second admin or to change anybody's role.
- The admin account cannot be deleted (so the admin cannot delete himself) and never gets a branch.
- Delete = soft delete (deleted_at). Stock rows are never touched.
- Usernames are unique case-insensitively, deleted users included.
"""

from __future__ import annotations

import re

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from ..models import ROLE_USER, Branch, User, utcnow
from ..security import MIN_PASSWORD_LENGTH, WeakPasswordError
from .errors import (
    AdminProtectedError,
    BranchNotFoundError,
    InvalidPasswordError,
    InvalidUsernameError,
    UserDeletedError,
    UsernameTakenError,
    UserNotDeletedError,
    UserNotFoundError,
)

USERNAME_RE = re.compile(r"[A-Za-z0-9_.\-]{3,64}")


def normalize_username(username) -> str:
    if not isinstance(username, str) or not USERNAME_RE.fullmatch(username.strip()):
        raise InvalidUsernameError("Username must be 3-64 characters: letters, digits, . _ -")
    return username.strip()


class UserService:
    def __init__(self, session: Session):
        self.session = session

    # --- queries ---------------------------------------------------------------------------

    def list_users(self, include_deleted: bool = False) -> list[User]:
        stmt = select(User).options(selectinload(User.branch)).order_by(User.role, User.username)
        if not include_deleted:
            stmt = stmt.where(User.deleted_at.is_(None))
        return list(self.session.execute(stmt).scalars())

    def get(self, user_id: int) -> User:
        user = self.session.get(User, user_id)
        if user is None:
            raise UserNotFoundError(user_id)
        return user

    def branches(self) -> list[Branch]:
        return list(self.session.execute(select(Branch).order_by(Branch.name)).scalars())

    # --- commands --------------------------------------------------------------------------

    def create_branch_user(self, username: str, password: str, branch_id: int) -> User:
        username = normalize_username(username)
        self._require_free_username(username)
        branch = self._require_branch(branch_id)
        user = User(username=username, role=ROLE_USER, branch=branch)
        self._set_password(user, password)
        self.session.add(user)
        self._commit()
        return user

    def update_user(self, user_id: int, username: str, branch_id: int | None) -> User:
        user = self._require_active(user_id)
        username = normalize_username(username)
        if username.lower() != user.username.lower():
            self._require_free_username(username, exclude_id=user.id)
        if user.is_admin:
            if branch_id is not None:
                raise AdminProtectedError("The admin account cannot have a branch.")
        else:
            user.branch = self._require_branch(branch_id)
        user.username = username
        self._commit()
        return user

    def change_password(self, user_id: int, password: str) -> User:
        user = self._require_active(user_id)
        self._set_password(user, password)
        self._commit()
        return user

    def soft_delete(self, actor: User, user_id: int) -> User:
        user = self.get(user_id)
        if user.is_admin or user.id == actor.id:
            raise AdminProtectedError("The admin account cannot be deleted.")
        if not user.is_active:
            raise UserDeletedError(user.username)
        user.deleted_at = utcnow()  # stock rows of the branch are not touched
        self._commit()
        return user

    def restore(self, user_id: int) -> User:
        user = self.get(user_id)
        if user.is_active:
            raise UserNotDeletedError(user.username)
        user.deleted_at = None
        self._commit()
        return user

    # --- helpers ---------------------------------------------------------------------------

    def _require_active(self, user_id: int) -> User:
        user = self.get(user_id)
        if not user.is_active:
            raise UserDeletedError(user.username)
        return user

    def _require_free_username(self, username: str, exclude_id: int | None = None) -> None:
        stmt = select(User.id).where(func.lower(User.username) == username.lower())
        if exclude_id is not None:
            stmt = stmt.where(User.id != exclude_id)
        if self.session.execute(stmt).first() is not None:
            raise UsernameTakenError(username)

    def _require_branch(self, branch_id) -> Branch:
        if isinstance(branch_id, bool) or not isinstance(branch_id, int):
            raise BranchNotFoundError(branch_id)
        branch = self.session.get(Branch, branch_id)
        if branch is None:
            raise BranchNotFoundError(branch_id)
        return branch

    @staticmethod
    def _set_password(user: User, password: str) -> None:
        try:
            user.set_password(password)
        except WeakPasswordError:
            raise InvalidPasswordError(
                f"Password must be at least {MIN_PASSWORD_LENGTH} characters."
            ) from None

    def _commit(self) -> None:
        try:
            self.session.commit()
        except Exception:
            self.session.rollback()
            raise
