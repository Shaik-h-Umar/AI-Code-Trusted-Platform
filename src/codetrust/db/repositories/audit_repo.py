"""Repository for audit log operations."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from codetrust.db.models.audit import AuditLog
from codetrust.db.models.base import AuditActorType


class AuditRepository:
    """Repository for audit log data access operations."""

    def __init__(self, session: Session):
        self.session = session

    def get_by_id(self, audit_id: int) -> AuditLog | None:
        """Get an audit log entry by its ID."""
        stmt = select(AuditLog).where(AuditLog.id == audit_id)
        return self.session.execute(stmt).scalar_one_or_none()

    def get_latest(self, limit: int = 100) -> Sequence[AuditLog]:
        """Get the most recent audit log entries."""
        stmt = select(AuditLog).order_by(AuditLog.id.desc()).limit(limit)
        return self.session.execute(stmt).scalars().all()

    def get_by_org(
        self,
        org_id: UUID,
        *,
        start_time: datetime | None = None,
        end_time: datetime | None = None,
        action: str | None = None,
        actor_type: AuditActorType | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> Sequence[AuditLog]:
        """Get audit log entries for an organization with optional filters."""
        stmt = select(AuditLog).where(AuditLog.org_id == org_id)

        if start_time:
            stmt = stmt.where(AuditLog.occurred_at >= start_time)
        if end_time:
            stmt = stmt.where(AuditLog.occurred_at <= end_time)
        if action:
            stmt = stmt.where(AuditLog.action == action)
        if actor_type:
            stmt = stmt.where(AuditLog.actor_type == actor_type)

        stmt = stmt.order_by(AuditLog.occurred_at.desc()).limit(limit).offset(offset)
        return self.session.execute(stmt).scalars().all()

    def get_by_actor(
        self,
        actor_user_id: UUID,
        *,
        start_time: datetime | None = None,
        end_time: datetime | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> Sequence[AuditLog]:
        """Get audit log entries for a specific actor."""
        stmt = select(AuditLog).where(AuditLog.actor_user_id == actor_user_id)

        if start_time:
            stmt = stmt.where(AuditLog.occurred_at >= start_time)
        if end_time:
            stmt = stmt.where(AuditLog.occurred_at <= end_time)

        stmt = stmt.order_by(AuditLog.occurred_at.desc()).limit(limit).offset(offset)
        return self.session.execute(stmt).scalars().all()

    def get_by_target(
        self,
        target_type: str,
        target_id: str,
        *,
        start_time: datetime | None = None,
        end_time: datetime | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> Sequence[AuditLog]:
        """Get audit log entries for a specific target."""
        stmt = select(AuditLog).where(AuditLog.target_type == target_type, AuditLog.target_id == target_id)

        if start_time:
            stmt = stmt.where(AuditLog.occurred_at >= start_time)
        if end_time:
            stmt = stmt.where(AuditLog.occurred_at <= end_time)

        stmt = stmt.order_by(AuditLog.occurred_at.desc()).limit(limit).offset(offset)
        return self.session.execute(stmt).scalars().all()

    def count_by_org(
        self,
        org_id: UUID,
        *,
        start_time: datetime | None = None,
        end_time: datetime | None = None,
        action: str | None = None,
        actor_type: AuditActorType | None = None,
    ) -> int:
        """Count audit log entries for an organization with optional filters."""
        stmt = select(func.count(AuditLog.id)).where(AuditLog.org_id == org_id)

        if start_time:
            stmt = stmt.where(AuditLog.occurred_at >= start_time)
        if end_time:
            stmt = stmt.where(AuditLog.occurred_at <= end_time)
        if action:
            stmt = stmt.where(AuditLog.action == action)
        if actor_type:
            stmt = stmt.where(AuditLog.actor_type == actor_type)

        return self.session.execute(stmt).scalar_one()

    def search_details(
        self,
        org_id: UUID,
        query: dict[str, Any],
        *,
        limit: int = 100,
        offset: int = 0,
    ) -> Sequence[AuditLog]:
        """Search audit log entries by JSONB details field.

        Uses PostgreSQL JSONB path operations for efficient querying.
        """
        stmt = select(AuditLog).where(AuditLog.org_id == org_id)

        # Build JSONB query conditions
        for key, value in query.items():
            if isinstance(value, dict) and "operator" in value:
                # Handle operators like {"operator": ">", "value": 100}
                op = value["operator"]
                val = value["value"]
                if op == ">":
                    stmt = stmt.where(AuditLog.details[key].astext.cast(int) > val)
                elif op == "<":
                    stmt = stmt.where(AuditLog.details[key].astext.cast(int) < val)
                elif op == ">=":
                    stmt = stmt.where(AuditLog.details[key].astext.cast(int) >= val)
                elif op == "<=":
                    stmt = stmt.where(AuditLog.details[key].astext.cast(int) <= val)
                elif op == "=":
                    stmt = stmt.where(AuditLog.details[key].astext == str(val))
                elif op == "!=":
                    stmt = stmt.where(AuditLog.details[key].astext != str(val))
                elif op == "contains":
                    stmt = stmt.where(AuditLog.details[key].astext.contains(str(val)))
            else:
                # Exact match
                stmt = stmt.where(AuditLog.details[key].astext == str(value))

        stmt = stmt.order_by(AuditLog.occurred_at.desc()).limit(limit).offset(offset)
        return self.session.execute(stmt).scalars().all()

    def get_chain_verification_range(
        self, start_id: int | None = None, end_id: int | None = None
    ) -> Sequence[AuditLog]:
        """Get audit logs in a range for chain verification.

        Returns logs ordered by ID ascending for chain verification.
        """
        stmt = select(AuditLog).order_by(AuditLog.id)

        if start_id:
            stmt = stmt.where(AuditLog.id > start_id)
        if end_id:
            stmt = stmt.where(AuditLog.id <= end_id)

        return self.session.execute(stmt).scalars().all()

    def get_first_log(self) -> AuditLog | None:
        """Get the first audit log entry (for chain verification)."""
        stmt = select(AuditLog).order_by(AuditLog.id).limit(1)
        return self.session.execute(stmt).scalar_one_or_none()

    def get_last_log(self) -> AuditLog | None:
        """Get the last audit log entry."""
        stmt = select(AuditLog).order_by(AuditLog.id.desc()).limit(1)
        return self.session.execute(stmt).scalar_one_or_none()

    def get_logs_since_id(self, audit_id: int, limit: int = 1000) -> Sequence[AuditLog]:
        """Get audit logs with ID greater than the given ID."""
        stmt = select(AuditLog).where(AuditLog.id > audit_id).order_by(AuditLog.id).limit(limit)
        return self.session.execute(stmt).scalars().all()
