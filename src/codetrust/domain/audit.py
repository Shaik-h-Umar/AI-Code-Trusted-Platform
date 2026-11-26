"""Hash-chained audit log service for CodeTrust.

This module provides tamper-evident audit logging using SHA-256 hash chaining.
Each audit log entry includes a hash of the previous entry, creating an
immutable chain that can be verified for integrity.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from codetrust.db.models.audit import AuditLog
from codetrust.db.models.base import AuditActorType
from codetrust.db.session import get_db


class AuditService:
    """Service for creating and verifying hash-chained audit logs."""

    def __init__(self, session: Session):
        self.session = session

    def _compute_hash(self, previous_hash: bytes | None, payload: dict[str, Any]) -> bytes:
        """Compute SHA-256 hash for an audit log entry.

        The hash is computed as: SHA256(previous_hash + "|" + canonical_json(payload))
        Returns 32-byte binary hash.
        """
        # Canonical JSON: sorted keys, no whitespace
        payload_json = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        if previous_hash:
            data = previous_hash + b"|" + payload_json.encode("utf-8")
        else:
            data = payload_json.encode("utf-8")
        return hashlib.sha256(data).digest()

    def _get_last_hash(self) -> bytes | None:
        """Get the hash of the most recent audit log entry."""
        stmt = select(AuditLog.row_hash).order_by(AuditLog.id.desc()).limit(1)
        result = self.session.execute(stmt).scalar_one_or_none()
        return result

    def log(
        self,
        *,
        action: str,
        actor_type: AuditActorType,
        actor_user_id: UUID | None = None,
        org_id: UUID | None = None,
        target_type: str | None = None,
        target_id: str | None = None,
        details: dict[str, Any] | None = None,
        ip_hash: bytes | None = None,
        user_agent: str | None = None,
    ) -> AuditLog:
        """Create a new audit log entry with hash chaining."""
        previous_hash = self._get_last_hash()

        # Build the payload for hashing (excludes the hash itself)
        payload = {
            "action": action,
            "actor_type": actor_type.value,
            "actor_user_id": str(actor_user_id) if actor_user_id else None,
            "org_id": str(org_id) if org_id else None,
            "target_type": target_type,
            "target_id": target_id,
            "details": details or {},
            "ip_hash": ip_hash.hex() if ip_hash else None,
            "user_agent": user_agent,
            "timestamp": datetime.utcnow().isoformat() + "Z",
        }

        # Compute the hash chain value
        row_hash = self._compute_hash(previous_hash, payload)

        # Create the audit log entry
        audit_log = AuditLog(
            id=None,  # autoincrement
            occurred_at=datetime.utcnow(),
            org_id=org_id,
            actor_type=actor_type,
            actor_user_id=actor_user_id,
            action=action,
            target_type=target_type,
            target_id=target_id,
            ip_hash=ip_hash,
            user_agent=user_agent,
            details=details or {},
            prev_hash=previous_hash,
            row_hash=row_hash,
        )

        self.session.add(audit_log)
        self.session.flush()
        return audit_log

    def verify_chain(self, start_id: int | None = None, end_id: int | None = None) -> bool:
        """Verify the integrity of the audit log hash chain.

        Args:
            start_id: Optional starting audit log ID (exclusive).
            end_id: Optional ending audit log ID (inclusive).

        Returns:
            True if the chain is valid, False otherwise.
        """
        stmt = select(AuditLog).order_by(AuditLog.id)
        if start_id:
            stmt = stmt.where(AuditLog.id > start_id)
        if end_id:
            stmt = stmt.where(AuditLog.id <= end_id)

        logs = self.session.execute(stmt).scalars().all()

        if not logs:
            return True

        previous_hash = None
        for log in logs:
            # Reconstruct payload
            payload = {
                "action": log.action,
                "actor_type": log.actor_type.value,
                "actor_user_id": str(log.actor_user_id) if log.actor_user_id else None,
                "org_id": str(log.org_id) if log.org_id else None,
                "target_type": log.target_type,
                "target_id": log.target_id,
                "details": log.details or {},
                "ip_hash": log.ip_hash.hex() if log.ip_hash else None,
                "user_agent": log.user_agent,
                "timestamp": log.occurred_at.isoformat() + "Z" if log.occurred_at else None,
            }

            # Verify hash chain
            expected_hash = self._compute_hash(previous_hash, payload)
            if expected_hash != log.row_hash:
                return False

            # Verify prev_hash links correctly
            if previous_hash is not None and log.prev_hash != previous_hash:
                return False

            previous_hash = log.row_hash

        return True


def get_audit_service() -> AuditService:
    """Get an AuditService instance with a new database session."""
    with get_db() as session:
        return AuditService(session)
