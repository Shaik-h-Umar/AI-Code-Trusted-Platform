"""SQLAlchemy models for organizations, users, and memberships."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID

if TYPE_CHECKING:
    from codetrust.db.models.github import GitHubInstallation, Repository

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Index, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import BYTEA
from sqlalchemy.orm import Mapped, mapped_column, relationship

from codetrust.db.models.base import (
    AccountType,
    Base,
    OrgRole,
    TimestampMixin,
    UUIDMixin,
)


class Organization(Base, UUIDMixin, TimestampMixin):
    __tablename__ = "organizations"

    provider: Mapped[str] = mapped_column(Text, nullable=False, default="github")
    external_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    login: Mapped[str] = mapped_column(Text, nullable=False)
    account_type: Mapped[AccountType] = mapped_column(nullable=False)
    avatar_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    data_retention_days: Mapped[int] = mapped_column(nullable=False, default=90)
    deleted_at: Mapped[datetime | None] = mapped_column(nullable=True)

    # Relationships
    memberships: Mapped[list[OrgMembership]] = relationship(
        back_populates="org", cascade="all, delete-orphan"
    )
    installations: Mapped[list[GitHubInstallation]] = relationship(
        back_populates="org", cascade="all, delete-orphan"
    )
    repositories: Mapped[list[Repository]] = relationship(back_populates="org", cascade="all, delete-orphan")

    __table_args__ = (
        UniqueConstraint("provider", "external_id", name="uq_org_provider_external"),
        Index("ix_org_login", "login", postgresql_ops={"login": "lower"}),
    )


class User(Base, UUIDMixin, TimestampMixin):
    __tablename__ = "users"

    github_user_id: Mapped[int] = mapped_column(BigInteger, nullable=False, unique=True)
    login: Mapped[str] = mapped_column(Text, nullable=False)
    display_name: Mapped[str | None] = mapped_column(Text, nullable=True)
    avatar_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    email_ciphertext: Mapped[bytes | None] = mapped_column(BYTEA, nullable=True)
    email_key_id: Mapped[int | None] = mapped_column(nullable=True)
    last_login_at: Mapped[datetime | None] = mapped_column(nullable=True)
    deleted_at: Mapped[datetime | None] = mapped_column(nullable=True)

    # Relationships
    memberships: Mapped[list[OrgMembership]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    sessions: Mapped[list[UserSession]] = relationship(back_populates="user", cascade="all, delete-orphan")

    __table_args__ = (
        Index("ix_users_login", "login", postgresql_ops={"login": "lower"}),
        CheckConstraint(
            "(email_ciphertext IS NULL) = (email_key_id IS NULL)",
            name="ck_user_email_key",
        ),
    )


class OrgMembership(Base):
    __tablename__ = "org_memberships"

    org_id: Mapped[UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"),
        primary_key=True,
    )
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        primary_key=True,
    )
    role: Mapped[OrgRole] = mapped_column(nullable=False, default=OrgRole.MEMBER)
    verified_at: Mapped[datetime] = mapped_column(nullable=False, default=datetime.utcnow)
    created_at: Mapped[datetime] = mapped_column(nullable=False, default=datetime.utcnow)

    # Relationships
    org: Mapped[Organization] = relationship(back_populates="memberships")
    user: Mapped[User] = relationship(back_populates="memberships")

    __table_args__ = (Index("ix_memberships_user", "user_id"),)


class UserSession(Base, UUIDMixin):
    __tablename__ = "user_sessions"

    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    token_hash: Mapped[bytes] = mapped_column(BYTEA, nullable=False, unique=True)
    csrf_hash: Mapped[bytes] = mapped_column(BYTEA, nullable=False)
    oauth_state_used: Mapped[bool] = mapped_column(nullable=False, default=True)
    user_agent: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    expires_at: Mapped[datetime] = mapped_column(nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(nullable=True)

    # Relationships
    user: Mapped[User] = relationship(back_populates="sessions")

    __table_args__ = (
        Index("ix_sessions_user", "user_id"),
        Index("ix_sessions_expiry", "expires_at", postgresql_where="revoked_at IS NULL"),
        CheckConstraint("expires_at > created_at", name="ck_session_expiry"),
        CheckConstraint("octet_length(token_hash) = 32", name="ck_token_hash_len"),
        CheckConstraint("octet_length(csrf_hash) = 32", name="ck_csrf_hash_len"),
    )
