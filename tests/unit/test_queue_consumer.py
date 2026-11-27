"""Unit tests for the queue consumer and stuck job reaper."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock, patch
from uuid import uuid4

import pytest
from sqlalchemy.orm import Session

from codetrust.db.models.base import AnalysisStatus, AuditActorType
from codetrust.db.models.runs import AnalysisRun
from codetrust.queue.consumer import QueueConsumer, StuckJobReaper, create_consumer, create_reaper


class TestQueueConsumer:
    """Tests for the QueueConsumer class."""

    @pytest.fixture
    def consumer(self) -> QueueConsumer:
        return QueueConsumer(worker_id="test-worker", poll_interval_s=2.0, lease_duration_s=300)

    @pytest.fixture
    def mock_session(self) -> MagicMock:
        return MagicMock(spec=Session)

    @pytest.fixture
    def sample_run(self) -> AnalysisRun:
        run = MagicMock(spec=AnalysisRun)
        run.id = uuid4()
        run.org_id = uuid4()
        run.repository_id = uuid4()
        run.pull_request_id = uuid4()
        run.status = AnalysisStatus.QUEUED
        run.attempt = 0
        run.max_attempts = 3
        run.locked_by = None
        run.locked_at = None
        run.heartbeat_at = None
        run.deadline_at = None
        run.started_at = None
        run.finished_at = None
        run.check_run_id = None
        run.conclusion = None
        run.updated_at = None
        return run

    def test_claim_next_run_no_work(self, consumer: QueueConsumer, mock_session: MagicMock) -> None:
        """Test claiming when no work is available returns None."""
        mock_session.execute.return_value.fetchone.return_value = None

        result = consumer.claim_next_run(mock_session)

        assert result is None
        mock_session.execute.assert_called_once()

    def test_claim_next_run_success(
        self, consumer: QueueConsumer, mock_session: MagicMock, sample_run: AnalysisRun
    ) -> None:
        """Test successful claim of a queued run."""
        mock_result = MagicMock()
        mock_result.__getitem__.return_value = sample_run.id
        mock_session.execute.return_value.fetchone.return_value = mock_result
        mock_session.get.return_value = sample_run

        with patch("codetrust.queue.consumer.get_settings") as mock_settings:
            mock_settings.return_value.run_deadline_min = 20
            with patch("codetrust.queue.consumer.AuditService") as mock_audit_service:
                result = consumer.claim_next_run(mock_session)

        assert result == sample_run
        # Verify the SQL UPDATE was executed with correct parameters
        mock_session.execute.assert_called()
        # The run object returned should have the updated status (in real DB it would be updated)
        # Since we're mocking, we verify the SQL was called and the run is returned
        mock_session.get.assert_called_once_with(AnalysisRun, sample_run.id)
        mock_audit_service.return_value.log.assert_called_once()

    def test_release_run_requeue(
        self, consumer: QueueConsumer, mock_session: MagicMock, sample_run: AnalysisRun
    ) -> None:
        """Test releasing a run back to QUEUED status."""
        sample_run.status = AnalysisStatus.CLONING
        sample_run.attempt = 1
        sample_run.started_at = datetime.now(UTC)
        _ = sample_run.status  # from_status (unused, but kept for clarity)

        with patch("codetrust.queue.consumer.AuditService") as mock_audit_service:
            consumer.release_run(
                mock_session,
                sample_run,
                AnalysisStatus.QUEUED,
                status_reason="Test requeue",
            )

        assert sample_run.status == AnalysisStatus.QUEUED
        assert sample_run.locked_by is None
        assert sample_run.locked_at is None
        assert sample_run.heartbeat_at is None
        assert sample_run.next_attempt_at is not None
        assert sample_run.status_reason == "Test requeue"
        mock_session.flush.assert_called_once()
        mock_audit_service.return_value.log.assert_called_once()

    def test_release_run_failed(
        self, consumer: QueueConsumer, mock_session: MagicMock, sample_run: AnalysisRun
    ) -> None:
        """Test releasing a run as FAILED."""
        sample_run.status = AnalysisStatus.SANDBOX_EXECUTING
        sample_run.started_at = datetime.now(UTC)
        sample_run.check_run_id = 12345

        with patch("codetrust.queue.consumer.AuditService") as mock_audit_service:
            consumer.release_run(
                mock_session,
                sample_run,
                AnalysisStatus.FAILED,
                error_code="TEST_ERROR",
                error_detail="Test error detail",
            )

        assert sample_run.status == AnalysisStatus.FAILED
        assert sample_run.locked_by is None
        assert sample_run.finished_at is not None
        assert sample_run.duration_ms is not None
        assert sample_run.error_code == "TEST_ERROR"
        assert sample_run.error_detail == "Test error detail"
        assert sample_run.conclusion == "FAILURE"
        mock_audit_service.return_value.log.assert_called_once()

    def test_release_run_timed_out(
        self, consumer: QueueConsumer, mock_session: MagicMock, sample_run: AnalysisRun
    ) -> None:
        """Test releasing a run as TIMED_OUT."""
        sample_run.status = AnalysisStatus.SANDBOX_EXECUTING
        sample_run.started_at = datetime.now(UTC)
        sample_run.check_run_id = 12345

        with patch("codetrust.queue.consumer.AuditService") as _mock_audit_service:
            consumer.release_run(
                mock_session,
                sample_run,
                AnalysisStatus.TIMED_OUT,
            )

        assert sample_run.status == AnalysisStatus.TIMED_OUT
        assert sample_run.conclusion == "FAILURE"  # GitHub uses FAILURE for timeouts

    def test_update_heartbeat_success(
        self, consumer: QueueConsumer, mock_session: MagicMock, sample_run: AnalysisRun
    ) -> None:
        """Test successful heartbeat update."""
        mock_session.execute.return_value.fetchone.return_value = MagicMock(
            __getitem__=lambda s, k: sample_run.id
        )

        result = consumer.update_heartbeat(mock_session, sample_run)

        assert result is True
        assert sample_run.heartbeat_at is not None
        assert sample_run.deadline_at is not None

    def test_update_heartbeat_lost_lease(
        self, consumer: QueueConsumer, mock_session: MagicMock, sample_run: AnalysisRun
    ) -> None:
        """Test heartbeat update when lease was lost."""
        mock_session.execute.return_value.fetchone.return_value = None

        result = consumer.update_heartbeat(mock_session, sample_run)

        assert result is False

    def test_advance_phase(
        self, consumer: QueueConsumer, mock_session: MagicMock, sample_run: AnalysisRun
    ) -> None:
        """Test advancing run to next phase."""
        sample_run.status = AnalysisStatus.CLONING

        with patch("codetrust.queue.consumer.AnalysisRunEvent") as mock_event_class:
            consumer.advance_phase(mock_session, sample_run, AnalysisStatus.TRIAGING)

        assert sample_run.status == AnalysisStatus.TRIAGING
        assert sample_run.heartbeat_at is not None
        assert sample_run.updated_at is not None
        mock_session.flush.assert_called_once()
        mock_session.add.assert_called_once()
        mock_event_class.assert_called_once()


class TestStuckJobReaper:
    """Tests for the StuckJobReaper class."""

    @pytest.fixture
    def reaper(self) -> StuckJobReaper:
        return StuckJobReaper(check_interval_s=30, max_attempts=3)

    @pytest.fixture
    def mock_session(self) -> MagicMock:
        return MagicMock(spec=Session)

    def test_scan_and_recover_no_stuck_jobs(self, reaper: StuckJobReaper, mock_session: MagicMock) -> None:
        """Test scan when no stuck jobs found."""
        mock_session.execute.return_value.fetchall.return_value = []

        actions = reaper.scan_and_recover(mock_session)

        assert actions == []
        mock_session.commit.assert_not_called()

    def test_scan_and_recover_requeue(self, reaper: StuckJobReaper, mock_session: MagicMock) -> None:
        """Test scan recovers stuck job by requeueing (attempt < max_attempts)."""
        now = datetime.now(UTC)
        run_id = uuid4()
        org_id = uuid4()

        # Mock stuck run row
        stuck_row = MagicMock()
        stuck_row.__iter__.return_value = iter(
            [
                run_id,
                org_id,
                "SANDBOX_EXECUTING",
                1,
                3,
                "worker-1",
                now - timedelta(minutes=10),
                now - timedelta(minutes=5),
            ]
        )

        mock_session.execute.return_value.fetchall.return_value = [stuck_row]

        # Mock the run object
        mock_run = MagicMock(spec=AnalysisRun)
        mock_run.id = run_id
        mock_run.org_id = org_id
        mock_run.status = AnalysisStatus.SANDBOX_EXECUTING
        mock_run.attempt = 1
        mock_run.max_attempts = 3
        mock_run.started_at = now - timedelta(minutes=20)
        mock_session.get.return_value = mock_run

        with patch("codetrust.queue.consumer.AuditService") as mock_audit_service:
            actions = reaper.scan_and_recover(mock_session)

        assert len(actions) == 1
        assert actions[0]["action"] == "requeued"
        assert actions[0]["run_id"] == str(run_id)
        assert mock_run.status == AnalysisStatus.QUEUED
        assert mock_run.locked_by is None
        assert mock_run.next_attempt_at is not None
        mock_session.commit.assert_called_once()
        mock_audit_service.return_value.log.assert_called_once_with(
            action="run.lease_recovered",
            actor_type=AuditActorType.WORKER,
            org_id=org_id,
            target_type="analysis_run",
            target_id=str(run_id),
            details={
                "previous_worker": "worker-1",
                "attempt": 1,
                "max_attempts": 3,
                "last_heartbeat": (now - timedelta(minutes=10)).isoformat(),
                "deadline": (now - timedelta(minutes=5)).isoformat(),
                "previous_status": "SANDBOX_EXECUTING",
                "backoff_seconds": 120,  # 60 * 2^1
            },
        )

    def test_scan_and_recover_max_attempts_failed(
        self, reaper: StuckJobReaper, mock_session: MagicMock
    ) -> None:
        """Test scan marks job as FAILED when max attempts exceeded."""
        now = datetime.now(UTC)
        run_id = uuid4()
        org_id = uuid4()

        # Mock stuck run row with attempt >= max_attempts
        stuck_row = MagicMock()
        stuck_row.__iter__.return_value = iter(
            [
                run_id,
                org_id,
                "SCORING",
                3,
                3,
                "worker-1",
                now - timedelta(minutes=10),
                now - timedelta(minutes=5),
            ]
        )

        mock_session.execute.return_value.fetchall.return_value = [stuck_row]

        # Mock the run object
        mock_run = MagicMock(spec=AnalysisRun)
        mock_run.id = run_id
        mock_run.org_id = org_id
        mock_run.status = AnalysisStatus.SCORING
        mock_run.attempt = 3
        mock_run.max_attempts = 3
        mock_run.started_at = now - timedelta(minutes=20)
        mock_session.get.return_value = mock_run

        with patch("codetrust.queue.consumer.AuditService") as mock_audit_service:
            actions = reaper.scan_and_recover(mock_session)

        assert len(actions) == 1
        assert actions[0]["action"] == "failed_max_attempts"
        assert mock_run.status == AnalysisStatus.FAILED
        assert mock_run.error_code == "LEASE_EXHAUSTED"
        assert mock_run.conclusion == "FAILURE"
        mock_audit_service.return_value.log.assert_called_once_with(
            action="run.lease_exhausted",
            actor_type=AuditActorType.WORKER,
            org_id=org_id,
            target_type="analysis_run",
            target_id=str(run_id),
            details={
                "previous_worker": "worker-1",
                "attempt": 3,
                "max_attempts": 3,
                "last_heartbeat": (now - timedelta(minutes=10)).isoformat(),
                "deadline": (now - timedelta(minutes=5)).isoformat(),
                "previous_status": "SCORING",
            },
        )

    def test_scan_and_recover_skip_missing_run(self, reaper: StuckJobReaper, mock_session: MagicMock) -> None:
        """Test scan skips row when run not found in DB."""
        now = datetime.now(UTC)
        run_id = uuid4()
        org_id = uuid4()

        stuck_row = MagicMock()
        stuck_row.__iter__.return_value = iter(
            [
                run_id,
                org_id,
                "SANDBOX_EXECUTING",
                1,
                3,
                "worker-1",
                now - timedelta(minutes=10),
                now - timedelta(minutes=5),
            ]
        )

        mock_session.execute.return_value.fetchall.return_value = [stuck_row]
        mock_session.get.return_value = None  # Run not found

        actions = reaper.scan_and_recover(mock_session)

        assert actions == []
        mock_session.commit.assert_not_called()


class TestFactoryFunctions:
    """Tests for factory functions."""

    @patch("codetrust.queue.consumer.get_settings")
    def test_create_consumer(self, mock_get_settings: MagicMock) -> None:
        """Test create_consumer uses settings."""
        mock_settings = MagicMock()
        mock_settings.worker_id = "configured-worker"
        mock_settings.worker_poll_interval_s = 5
        mock_settings.worker_concurrency = 2
        mock_settings.run_deadline_min = 30
        mock_get_settings.return_value = mock_settings

        consumer = create_consumer()

        assert consumer.worker_id == "configured-worker"
        assert consumer.poll_interval_s == 5
        assert consumer.batch_size == 2
        assert consumer.lease_duration_s == 30 * 60

    @patch("codetrust.queue.consumer.get_settings")
    def test_create_consumer_override_worker_id(self, mock_get_settings: MagicMock) -> None:
        """Test create_consumer allows worker_id override."""
        mock_settings = MagicMock()
        mock_settings.worker_id = "configured-worker"
        mock_settings.worker_poll_interval_s = 5
        mock_settings.worker_concurrency = 2
        mock_settings.run_deadline_min = 30
        mock_get_settings.return_value = mock_settings

        consumer = create_consumer(worker_id="custom-worker")

        assert consumer.worker_id == "custom-worker"

    def test_create_reaper(self) -> None:
        """Test create_reaper returns configured reaper."""
        reaper = create_reaper()

        assert reaper.check_interval_s == 30
        assert reaper.max_attempts == 3
