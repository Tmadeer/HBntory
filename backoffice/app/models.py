"""SQLAlchemy models: branches, users, stock.

Rules (docs/DATABASE.md):
- A user with role 'user' belongs to exactly one branch; the single 'admin' has no branch.
- Stock is (branch_id, product_sku) -> quantity, quantity >= 0. No product data is stored:
  name, description, price, images and other metadata stay in the external Product API.
- Users are soft-deleted (deleted_at), never removed.
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    func,
    text,
)
from flask_login import UserMixin
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .extensions import db
from .security import hash_password, verify_password

ROLE_ADMIN = "admin"
ROLE_USER = "user"
ROLES = (ROLE_ADMIN, ROLE_USER)


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utcnow,
        onupdate=utcnow,
        server_default=func.now(),
    )


class Branch(TimestampMixin, db.Model):
    __tablename__ = "branches"
    __table_args__ = (CheckConstraint("length(trim(name)) > 0", name="name_not_empty"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False, unique=True)
    location: Mapped[str | None] = mapped_column(String(200))

    users: Mapped[list[User]] = relationship(back_populates="branch")
    stock_items: Mapped[list[Stock]] = relationship(
        back_populates="branch", order_by="Stock.product_sku"
    )

    def __repr__(self) -> str:
        return f"<Branch {self.id} {self.name!r}>"


class User(TimestampMixin, UserMixin, db.Model):
    """Flask-Login user. `is_active` (below) overrides UserMixin: soft-deleted = inactive."""

    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("role IN ('admin', 'user')", name="role_valid"),
        # role = 'user'  -> exactly one branch; role = 'admin' -> no branch (and no stock rights).
        CheckConstraint(
            "(role = 'admin' AND branch_id IS NULL) OR (role = 'user' AND branch_id IS NOT NULL)",
            name="role_branch_consistent",
        ),
        CheckConstraint("length(trim(username)) > 0", name="username_not_empty"),
        # At most one admin row (deleted or not): a partial unique index on role.
        Index(
            "uq_users_single_admin",
            "role",
            unique=True,
            sqlite_where=text("role = 'admin'"),
            postgresql_where=text("role = 'admin'"),
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(16), nullable=False, default=ROLE_USER)
    branch_id: Mapped[int | None] = mapped_column(
        ForeignKey("branches.id", ondelete="RESTRICT"), index=True
    )
    # Soft delete: NULL = active. The row is never removed.
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    branch: Mapped[Branch | None] = relationship(back_populates="users")

    @property
    def is_admin(self) -> bool:
        return self.role == ROLE_ADMIN

    @property
    def is_active(self) -> bool:
        return self.deleted_at is None

    @property
    def can_manage_stock(self) -> bool:
        return self.is_active and self.role == ROLE_USER and self.branch_id is not None

    @property
    def session_fingerprint(self) -> str:
        """Changes whenever the password changes (new salt), ending every other session."""
        return self.password_hash[-16:]

    def get_id(self) -> str:
        # Stored in the session by Flask-Login; load_user checks both parts.
        return f"{self.id}:{self.session_fingerprint}"

    def set_password(self, password: str) -> None:
        self.password_hash = hash_password(password)

    def check_password(self, password: str) -> bool:
        return verify_password(self.password_hash, password)

    def soft_delete(self) -> None:
        if self.deleted_at is None:
            self.deleted_at = utcnow()

    def __repr__(self) -> str:
        return f"<User {self.id} {self.username!r} {self.role}>"


class Stock(TimestampMixin, db.Model):
    __tablename__ = "stock"
    __table_args__ = (
        UniqueConstraint("branch_id", "product_sku", name="uq_stock_branch_id_product_sku"),
        CheckConstraint("quantity >= 0", name="quantity_non_negative"),
        CheckConstraint("length(trim(product_sku)) > 0", name="product_sku_not_empty"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    branch_id: Mapped[int] = mapped_column(
        ForeignKey("branches.id", ondelete="RESTRICT"), nullable=False
    )
    # The product identifier in the external Product API (e.g. HB-LAP-1001). Not its numeric id.
    product_sku: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    quantity: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )

    branch: Mapped[Branch] = relationship(back_populates="stock_items")

    def __repr__(self) -> str:
        return f"<Stock branch={self.branch_id} {self.product_sku} x{self.quantity}>"
