"""SQLAlchemy models for audit logs and worker heartbeats."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import BigInteger, CheckConstraint, ForeignKey, Index, Text
from sqlalchemy.dialects.postgresql import BYTEA, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from codetrust.db.models.base import (
    AuditActorType,
    Base,
)


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    occurred_at: Mapped[datetime] = mapped_column(nullable=False, default=datetime.utcnow)
    org_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("organizations.id", ondelete="SET NULL"), nullable=True
    )
    actor_type: Mapped[AuditActorType] = mapped_column(nullable=False)
    actor_user_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    action: Mapped[str] = mapped_column(Text, nullable=False)
    target_type: Mapped[str | None] = mapped_column(Text, nullable=True)
    target_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    ip_hash: Mapped[bytes | None] = mapped_column(BYTEA, nullable=True)
    user_agent: Mapped[str | None] = mapped_column(Text, nullable=True)
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    prev_hash: Mapped[bytes | None] = mapped_column(BYTEA, nullable=True)
    row_hash: Mapped[bytes] = mapped_column(BYTEA, nullable=False)

    __table_args__ = (
        Index("ix_audit_time", "occurred_at"),
        Index("ix_audit_org_time", "org_id", "occurred_at"),
        Index("ix_audit_action", "action", "occurred_at"),
        Index(
            "ix_audit_details",
            "details",
            postgresql_using="gin",
            postgresql_ops={"details": "jsonb_path_ops"},
        ),
        CheckConstraint("action ~ '^[a-z_]+(\.[a-z_]+)+$'", name="ck_audit_action"),
        CheckConstraint("ip_hash IS NULL OR octet_length(ip_hash) = 32", name="ck_audit_ip_hash"),
        CheckConstraint("prev_hash IS NULL OR octet_length(prev_hash) = 32", name="ck_audit_prev_hash"),
        CheckConstraint("octet_length(row_hash) = 32", name="ck_audit_row_hash"),
        CheckConstraint("jsonb_typeof(details) = 'object'", name="ck_audit_details_obj"),
    )


class WorkerHeartbeat(Base):
    __tablename__ = "worker_heartbeats"

    worker_id: Mapped[str] = mapped_column(Text, primary_key=True)
    version: Mapped[str] = mapped_column(Text, nullable=False)
    started_at: Mapped[datetime] = mapped_column(nullable=False, default=datetime.utcnow)
    last_seen_at: Mapped[datetime] = mapped_column(nullable=False, default=datetime.utcnow)
    current_run_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("analysis_runs.id", ondelete="SET NULL"),
        nullable=True,
    )
    sandbox_ok: Mapped[bool] = mapped_column(nullable=False, default=False)
    sandbox_runtime: Mapped[str | None] = mapped_column(Text, nullable=True)

    __table_args__ = (Index("ix_workers_seen", "last_seen_at"),)
