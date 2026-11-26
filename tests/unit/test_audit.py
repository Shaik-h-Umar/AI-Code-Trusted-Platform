"""Unit tests for the audit service and repository."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from unittest.mock import MagicMock
from uuid import uuid4

from codetrust.db.models.audit import AuditLog
from codetrust.db.models.base import AuditActorType
from codetrust.db.repositories.audit_repo import AuditRepository
from codetrust.domain.audit import AuditService


class TestAuditService:
    """Tests for the AuditService hash-chained audit logging."""

    def test_compute_hash_first_entry(self, mock_db_session):
        """Test hash computation for the first audit log entry (no previous hash)."""
        service = AuditService(mock_db_session)

        payload: dict[str, Any] = {
            "action": "test.action",
            "actor_type": "USER",
            "actor_user_id": str(uuid4()),
            "org_id": str(uuid4()),
            "target_type": "repository",
            "target_id": "123",
            "details": {"key": "value"},
            "ip_hash": None,
            "user_agent": "test-agent",
            "timestamp": "2024-01-01T00:00:00Z",
        }

        hash_result = service._compute_hash(None, payload)

        assert isinstance(hash_result, bytes)
        assert len(hash_result) == 32  # SHA-256 produces 32 bytes

    def test_compute_hash_chained(self, mock_db_session):
        """Test hash computation with previous hash (chained)."""
        service = AuditService(mock_db_session)

        payload1: dict[str, Any] = {
            "action": "test.action1",
            "actor_type": "USER",
            "actor_user_id": str(uuid4()),
            "org_id": str(uuid4()),
            "target_type": "repository",
            "target_id": "123",
            "details": {"key": "value1"},
            "ip_hash": None,
            "user_agent": "test-agent",
            "timestamp": "2024-01-01T00:00:00Z",
        }

        payload2: dict[str, Any] = {
            "action": "test.action2",
            "actor_type": "USER",
            "actor_user_id": str(uuid4()),
            "org_id": str(uuid4()),
            "target_type": "repository",
            "target_id": "456",
            "details": {"key": "value2"},
            "ip_hash": None,
            "user_agent": "test-agent",
            "timestamp": "2024-01-01T00:00:01Z",
        }

        hash1 = service._compute_hash(None, payload1)
        hash2 = service._compute_hash(hash1, payload2)

        assert hash1 != hash2
        assert len(hash1) == 32
        assert len(hash2) == 32

    def test_compute_hash_deterministic(self, mock_db_session):
        """Test that hash computation is deterministic for same inputs."""
        service = AuditService(mock_db_session)

        payload: dict[str, Any] = {
            "action": "test.action",
            "actor_type": "USER",
            "actor_user_id": str(uuid4()),
            "org_id": str(uuid4()),
            "target_type": "repository",
            "target_id": "123",
            "details": {"key": "value"},
            "ip_hash": None,
            "user_agent": "test-agent",
            "timestamp": "2024-01-01T00:00:00Z",
        }

        hash1 = service._compute_hash(None, payload)
        hash2 = service._compute_hash(None, payload)

        assert hash1 == hash2

    def test_verify_chain_valid(self, mock_db_session):
        """Test chain verification passes for valid chain."""
        service = AuditService(mock_db_session)

        # Create mock logs with valid chain
        log1 = MagicMock(spec=AuditLog)
        log1.id = 1
        log1.action = "action1"
        log1.actor_type = AuditActorType.USER
        log1.actor_user_id = uuid4()
        log1.org_id = uuid4()
        log1.target_type = None
        log1.target_id = None
        log1.details = {}
        log1.ip_hash = None
        log1.user_agent = None
        log1.occurred_at = datetime(2024, 1, 1, 0, 0, 0)
        log1.prev_hash = None
        log1.row_hash = b"hash1" + b"0" * 27  # 32 bytes

        log2 = MagicMock(spec=AuditLog)
        log2.id = 2
        log2.action = "action2"
        log2.actor_type = AuditActorType.USER
        log2.actor_user_id = uuid4()
        log2.org_id = uuid4()
        log2.target_type = None
        log2.target_id = None
        log2.details = {}
        log2.ip_hash = None
        log2.user_agent = None
        log2.occurred_at = datetime(2024, 1, 1, 0, 0, 1)
        log2.prev_hash = log1.row_hash
        log2.row_hash = b"hash2" + b"0" * 27  # 32 bytes

        # Mock the query to return our logs
        mock_scalars = MagicMock()
        mock_scalars.all.return_value = [log1, log2]
        mock_result = MagicMock()
        mock_result.scalars.return_value = mock_scalars
        mock_db_session.execute.return_value = mock_result

        # Verify the chain - we need to override _compute_hash to return expected values
        def mock_compute_hash(prev_hash, payload):
            if prev_hash is None:
                return log1.row_hash
            return log2.row_hash

        service._compute_hash = mock_compute_hash

        result = service.verify_chain()
        assert result is True

    def test_verify_chain_invalid_tampered(self, mock_db_session):
        """Test chain verification fails when entry is tampered."""
        service = AuditService(mock_db_session)

        # Create mock logs where second log has wrong hash
        log1 = MagicMock(spec=AuditLog)
        log1.id = 1
        log1.action = "action1"
        log1.actor_type = AuditActorType.USER
        log1.actor_user_id = uuid4()
        log1.org_id = uuid4()
        log1.target_type = None
        log1.target_id = None
        log1.details = {}
        log1.ip_hash = None
        log1.user_agent = None
        log1.occurred_at = datetime(2024, 1, 1, 0, 0, 0)
        log1.prev_hash = None
        log1.row_hash = b"hash1" + b"0" * 27

        log2 = MagicMock(spec=AuditLog)
        log2.id = 2
        log2.action = "action2"
        log2.actor_type = AuditActorType.USER
        log2.actor_user_id = uuid4()
        log2.org_id = uuid4()
        log2.target_type = None
        log2.target_id = None
        log2.details = {"tampered": True}  # Tampered!
        log2.ip_hash = None
        log2.user_agent = None
        log2.occurred_at = datetime(2024, 1, 1, 0, 0, 1)
        log2.prev_hash = log1.row_hash
        log2.row_hash = b"wrong_hash" + b"0" * 24  # Wrong hash!

        mock_scalars = MagicMock()
        mock_scalars.all.return_value = [log1, log2]
        mock_result = MagicMock()
        mock_result.scalars.return_value = mock_scalars
        mock_db_session.execute.return_value = mock_result

        # Mock _compute_hash to return correct hash for log1, different for log2
        def mock_compute_hash(prev_hash, payload):
            if prev_hash is None:
                return log1.row_hash
            return b"correct_hash" + b"0" * 22  # Different from log2.row_hash

        service._compute_hash = mock_compute_hash

        result = service.verify_chain()
        assert result is False

    def test_verify_chain_prev_hash_mismatch(self, mock_db_session):
        """Test chain verification fails when prev_hash doesn't match."""
        service = AuditService(mock_db_session)

        log1 = MagicMock(spec=AuditLog)
        log1.id = 1
        log1.action = "action1"
        log1.actor_type = AuditActorType.USER
        log1.actor_user_id = uuid4()
        log1.org_id = uuid4()
        log1.target_type = None
        log1.target_id = None
        log1.details = {}
        log1.ip_hash = None
        log1.user_agent = None
        log1.occurred_at = datetime(2024, 1, 1, 0, 0, 0)
        log1.prev_hash = None
        log1.row_hash = b"hash1" + b"0" * 27

        log2 = MagicMock(spec=AuditLog)
        log2.id = 2
        log2.action = "action2"
        log2.actor_type = AuditActorType.USER
        log2.actor_user_id = uuid4()
        log2.org_id = uuid4()
        log2.target_type = None
        log2.target_id = None
        log2.details = {}
        log2.ip_hash = None
        log2.user_agent = None
        log2.occurred_at = datetime(2024, 1, 1, 0, 0, 1)
        log2.prev_hash = b"different_hash" + b"0" * 20  # Doesn't match log1.row_hash!
        log2.row_hash = b"hash2" + b"0" * 27

        mock_scalars = MagicMock()
        mock_scalars.all.return_value = [log1, log2]
        mock_result = MagicMock()
        mock_result.scalars.return_value = mock_scalars
        mock_db_session.execute.return_value = mock_result

        def mock_compute_hash(prev_hash, payload):
            if prev_hash is None:
                return log1.row_hash
            return log2.row_hash

        service._compute_hash = mock_compute_hash

        result = service.verify_chain()
        assert result is False

    def test_verify_chain_empty(self, mock_db_session):
        """Test chain verification on empty database."""
        service = AuditService(mock_db_session)

        mock_scalars = MagicMock()
        mock_scalars.all.return_value = []
        mock_result = MagicMock()
        mock_result.scalars.return_value = mock_scalars
        mock_db_session.execute.return_value = mock_result

        result = service.verify_chain()
        assert result is True

    def test_verify_chain_partial_range(self, mock_db_session):
        """Test chain verification on a partial range."""
        service = AuditService(mock_db_session)

        log1 = MagicMock(spec=AuditLog)
        log1.id = 1
        log1.action = "action1"
        log1.actor_type = AuditActorType.USER
        log1.actor_user_id = uuid4()
        log1.org_id = uuid4()
        log1.target_type = None
        log1.target_id = None
        log1.details = {}
        log1.ip_hash = None
        log1.user_agent = None
        log1.occurred_at = datetime(2024, 1, 1, 0, 0, 0)
        log1.prev_hash = None
        log1.row_hash = b"hash1" + b"0" * 27

        log2 = MagicMock(spec=AuditLog)
        log2.id = 2
        log2.action = "action2"
        log2.actor_type = AuditActorType.USER
        log2.actor_user_id = uuid4()
        log2.org_id = uuid4()
        log2.target_type = None
        log2.target_id = None
        log2.details = {}
        log2.ip_hash = None
        log2.user_agent = None
        log2.occurred_at = datetime(2024, 1, 1, 0, 0, 1)
        log2.prev_hash = log1.row_hash
        log2.row_hash = b"hash2" + b"0" * 27

        mock_scalars = MagicMock()
        mock_scalars.all.return_value = [log1, log2]
        mock_result = MagicMock()
        mock_result.scalars.return_value = mock_scalars
        mock_db_session.execute.return_value = mock_result

        def mock_compute_hash(prev_hash, payload):
            if prev_hash is None:
                return log1.row_hash
            return log2.row_hash

        service._compute_hash = mock_compute_hash

        # Verify only from log1 (exclusive) to log2 (inclusive) - should only check log2
        result = service.verify_chain(start_id=1, end_id=2)
        assert result is True


class TestAuditRepository:
    """Tests for the AuditRepository data access layer."""

    def test_get_by_id(self, mock_db_session):
        """Test retrieving an audit log by ID."""
        repo = AuditRepository(mock_db_session)

        mock_log = MagicMock(spec=AuditLog)
        mock_log.id = 1
        mock_log.action = "test.action"

        mock_db_session.execute.return_value.scalar_one_or_none.return_value = mock_log

        retrieved = repo.get_by_id(1)
        assert retrieved is not None
        assert retrieved.id == 1
        assert retrieved.action == "test.action"

    def test_get_by_id_not_found(self, mock_db_session):
        """Test retrieving non-existent audit log returns None."""
        repo = AuditRepository(mock_db_session)

        mock_db_session.execute.return_value.scalar_one_or_none.return_value = None

        retrieved = repo.get_by_id(999999)
        assert retrieved is None

    def test_get_latest(self, mock_db_session):
        """Test retrieving latest audit logs."""
        repo = AuditRepository(mock_db_session)

        mock_logs = [
            MagicMock(spec=AuditLog, id=3, action="action3"),
            MagicMock(spec=AuditLog, id=2, action="action2"),
            MagicMock(spec=AuditLog, id=1, action="action1"),
        ]

        mock_scalars = MagicMock()
        mock_scalars.all.return_value = mock_logs
        mock_result = MagicMock()
        mock_result.scalars.return_value = mock_scalars
        mock_db_session.execute.return_value = mock_result

        latest = repo.get_latest(limit=3)
        assert len(latest) == 3
        assert latest[0].action == "action3"
        assert latest[1].action == "action2"
        assert latest[2].action == "action1"

    def test_get_by_org(self, mock_db_session):
        """Test retrieving audit logs for an organization."""
        repo = AuditRepository(mock_db_session)
        org_id = uuid4()

        mock_logs = [
            MagicMock(spec=AuditLog, org_id=org_id, action="action1"),
            MagicMock(spec=AuditLog, org_id=org_id, action="action2"),
        ]

        mock_scalars = MagicMock()
        mock_scalars.all.return_value = mock_logs
        mock_result = MagicMock()
        mock_result.scalars.return_value = mock_scalars
        mock_db_session.execute.return_value = mock_result

        org_logs = repo.get_by_org(org_id)
        assert len(org_logs) == 2
        assert all(log.org_id == org_id for log in org_logs)

    def test_get_by_actor(self, mock_db_session):
        """Test retrieving audit logs for a specific actor."""
        repo = AuditRepository(mock_db_session)
        user_id = uuid4()

        mock_logs = [
            MagicMock(spec=AuditLog, actor_user_id=user_id, action="action1"),
            MagicMock(spec=AuditLog, actor_user_id=user_id, action="action2"),
        ]

        mock_scalars = MagicMock()
        mock_scalars.all.return_value = mock_logs
        mock_result = MagicMock()
        mock_result.scalars.return_value = mock_scalars
        mock_db_session.execute.return_value = mock_result

        logs = repo.get_by_actor(user_id)
        assert len(logs) == 2
        assert all(log.actor_user_id == user_id for log in logs)

    def test_get_by_target(self, mock_db_session):
        """Test retrieving audit logs for a specific target."""
        repo = AuditRepository(mock_db_session)

        mock_logs = [
            MagicMock(spec=AuditLog, target_type="repo", target_id="1", action="action1"),
            MagicMock(spec=AuditLog, target_type="repo", target_id="1", action="action2"),
        ]

        mock_scalars = MagicMock()
        mock_scalars.all.return_value = mock_logs
        mock_result = MagicMock()
        mock_result.scalars.return_value = mock_scalars
        mock_db_session.execute.return_value = mock_result

        logs = repo.get_by_target("repo", "1")
        assert len(logs) == 2
        assert all(log.target_type == "repo" and log.target_id == "1" for log in logs)

    def test_count_by_org(self, mock_db_session):
        """Test counting audit logs for an organization."""
        repo = AuditRepository(mock_db_session)
        org_id = uuid4()

        mock_result = MagicMock()
        mock_result.scalar_one.return_value = 5
        mock_db_session.execute.return_value = mock_result

        count = repo.count_by_org(org_id)
        assert count == 5

    def test_get_first_log(self, mock_db_session):
        """Test retrieving the first audit log entry."""
        repo = AuditRepository(mock_db_session)

        mock_log = MagicMock(spec=AuditLog)
        mock_log.id = 1
        mock_log.action = "action1"

        mock_db_session.execute.return_value.scalar_one_or_none.return_value = mock_log

        first = repo.get_first_log()
        assert first is not None
        assert first.id == 1

    def test_get_last_log(self, mock_db_session):
        """Test retrieving the last audit log entry."""
        repo = AuditRepository(mock_db_session)

        mock_log = MagicMock(spec=AuditLog)
        mock_log.id = 3
        mock_log.action = "action3"

        mock_db_session.execute.return_value.scalar_one_or_none.return_value = mock_log

        last = repo.get_last_log()
        assert last is not None
        assert last.id == 3

    def test_get_logs_since_id(self, mock_db_session):
        """Test retrieving audit logs since a given ID."""
        repo = AuditRepository(mock_db_session)

        mock_logs = [
            MagicMock(spec=AuditLog, id=2, action="action2"),
            MagicMock(spec=AuditLog, id=3, action="action3"),
        ]

        mock_scalars = MagicMock()
        mock_scalars.all.return_value = mock_logs
        mock_result = MagicMock()
        mock_result.scalars.return_value = mock_scalars
        mock_db_session.execute.return_value = mock_result

        logs = repo.get_logs_since_id(1, limit=10)
        assert len(logs) == 2
        assert logs[0].id == 2
        assert logs[1].id == 3

    def test_get_chain_verification_range(self, mock_db_session):
        """Test retrieving logs for chain verification in order."""
        repo = AuditRepository(mock_db_session)

        mock_logs = [
            MagicMock(spec=AuditLog, id=2, action="action2"),
            MagicMock(spec=AuditLog, id=3, action="action3"),
        ]

        mock_scalars = MagicMock()
        mock_scalars.all.return_value = mock_logs
        mock_result = MagicMock()
        mock_result.scalars.return_value = mock_scalars
        mock_db_session.execute.return_value = mock_result

        logs = repo.get_chain_verification_range(start_id=1, end_id=3)
        assert len(logs) == 2  # start_id is exclusive
        assert logs[0].id == 2
        assert logs[1].id == 3
