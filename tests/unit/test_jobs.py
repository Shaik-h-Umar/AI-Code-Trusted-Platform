"""Unit tests for maintenance jobs."""

from __future__ import annotations

from datetime import datetime, timedelta
from unittest.mock import MagicMock, patch
from uuid import uuid4

from codetrust.db.models.base import AnalysisStatus
from codetrust.jobs.retention import (
    purge_old_evidence_artifacts,
    purge_old_findings,
    run_all_jobs,
    run_reaper_job,
    run_retention_job,
    run_sandbox_check_job,
)


class TestRetentionJob:
    """Tests for retention job functions."""

    def test_purge_old_evidence_artifacts(self) -> None:
        """Test purging old evidence artifacts."""
        mock_session = MagicMock()
        mock_result = MagicMock()
        mock_result.rowcount = 5
        mock_session.execute.return_value = mock_result

        cutoff = datetime.utcnow() - timedelta(days=90)

        count = purge_old_evidence_artifacts(mock_session, cutoff)
        assert count == 5
        mock_session.execute.assert_called_once()

    def test_purge_old_findings(self) -> None:
        """Test purging old findings."""
        mock_session = MagicMock()
        mock_result = MagicMock()
        mock_result.rowcount = 3
        mock_session.execute.return_value = mock_result

        cutoff = datetime.utcnow() - timedelta(days=90)

        count = purge_old_findings(mock_session, cutoff)
        assert count == 3
        mock_session.execute.assert_called_once()

    @patch("codetrust.jobs.retention.get_session_factory")
    def test_run_retention_job_no_orgs(self, mock_session_factory) -> None:
        """Test retention job with no organizations."""
        mock_session = MagicMock()
        mock_result = MagicMock()
        mock_result.fetchall.return_value = []
        mock_session.execute.return_value = mock_result

        mock_cm = MagicMock()
        mock_cm.__enter__.return_value = mock_session
        mock_cm.__exit__.return_value = None
        mock_session_factory.return_value.return_value = mock_cm

        results = run_retention_job()

        assert results["evidence_artifacts"] == 0
        assert results["findings"] == 0

    @patch("codetrust.jobs.retention.get_session_factory")
    def test_run_retention_job_with_orgs(self, mock_session_factory) -> None:
        """Test retention job with organizations."""
        mock_org = MagicMock()
        mock_org.id = uuid4()
        mock_org.data_retention_days = 30

        mock_session = MagicMock()
        # First call: org query, subsequent calls: purge operations
        mock_org_result = MagicMock()
        mock_org_result.fetchall.return_value = [mock_org]

        mock_purge_result = MagicMock()
        mock_purge_result.rowcount = 2

        # Use side_effect to return different results for each call
        mock_session.execute.side_effect = [
            mock_org_result,  # First call: org query
            mock_purge_result,  # Second call: purge evidence
            mock_purge_result,  # Third call: purge findings
        ]

        # Create a mock context manager for the session
        mock_cm = MagicMock()
        mock_cm.__enter__.return_value = mock_session
        mock_cm.__exit__.return_value = None

        # get_session_factory() returns a callable that returns the context manager
        mock_session_factory.return_value.return_value = mock_cm

        results = run_retention_job()

        assert results["evidence_artifacts"] >= 0
        assert results["findings"] >= 0
        mock_session.commit.assert_called_once()


class TestReaperJob:
    """Tests for reaper job."""

    @patch("codetrust.jobs.retention.get_session_factory")
    def test_run_reaper_job_no_stale_runs(self, mock_session_factory) -> None:
        """Test reaper job with no stale runs."""
        mock_session = MagicMock()
        mock_result = MagicMock()
        mock_result.fetchall.return_value = []
        mock_session.execute.return_value = mock_result

        mock_cm = MagicMock()
        mock_cm.__enter__.return_value = mock_session
        mock_cm.__exit__.return_value = None
        mock_session_factory.return_value.return_value = mock_cm

        results = run_reaper_job()
        assert results["requeued"] == 0
        assert results["failed"] == 0

    @patch("codetrust.jobs.retention.get_session_factory")
    def test_run_reaper_job_requeues_stale_run(self, mock_session_factory) -> None:
        """Test reaper job requeues stale run within max attempts."""
        mock_run = MagicMock()
        mock_run.id = uuid4()
        mock_run.attempt = 1
        mock_run.max_attempts = 3
        mock_run.status = AnalysisStatus.STATIC_SCANNING
        mock_run.heartbeat_at = datetime.utcnow() - timedelta(seconds=120)

        mock_session = MagicMock()
        mock_result = MagicMock()
        mock_result.fetchall.return_value = [mock_run]
        mock_session.execute.return_value = mock_result

        mock_cm = MagicMock()
        mock_cm.__enter__.return_value = mock_session
        mock_cm.__exit__.return_value = None
        mock_session_factory.return_value.return_value = mock_cm

        results = run_reaper_job()

        assert results["requeued"] == 1
        assert results["failed"] == 0
        mock_session.commit.assert_called_once()

    @patch("codetrust.jobs.retention.get_session_factory")
    def test_run_reaper_job_fails_exhausted_run(self, mock_session_factory) -> None:
        """Test reaper job marks FAILED when max attempts exhausted."""
        mock_run = MagicMock()
        mock_run.id = uuid4()
        mock_run.attempt = 3
        mock_run.max_attempts = 3
        mock_run.status = AnalysisStatus.SANDBOX_EXECUTING
        mock_run.heartbeat_at = datetime.utcnow() - timedelta(seconds=120)

        mock_session = MagicMock()
        mock_result = MagicMock()
        mock_result.fetchall.return_value = [mock_run]
        mock_session.execute.return_value = mock_result

        mock_cm = MagicMock()
        mock_cm.__enter__.return_value = mock_session
        mock_cm.__exit__.return_value = None
        mock_session_factory.return_value.return_value = mock_cm

        results = run_reaper_job()

        assert results["requeued"] == 0
        assert results["failed"] == 1
        mock_session.commit.assert_called_once()


class TestSandboxCheckJob:
    """Tests for sandbox check job."""

    @patch("codetrust.jobs.retention.SandboxRunner")
    def test_run_sandbox_check_job_healthy(self, mock_runner_class) -> None:
        """Test sandbox check job with healthy sandbox."""
        mock_runner = MagicMock()
        mock_runner.healthcheck.return_value = True
        mock_runner_class.return_value = mock_runner

        results = run_sandbox_check_job()

        assert results["healthy"] == 1
        assert results["orphan_containers_cleaned"] == 0
        mock_runner.healthcheck.assert_called_once()

    @patch("codetrust.jobs.retention.SandboxRunner")
    def test_run_sandbox_check_job_unhealthy(self, mock_runner_class) -> None:
        """Test sandbox check job with unhealthy sandbox."""
        mock_runner = MagicMock()
        mock_runner.healthcheck.return_value = False
        mock_runner_class.return_value = mock_runner

        results = run_sandbox_check_job()

        assert results["healthy"] == 0
        assert results["orphan_containers_cleaned"] == 0


class TestAllJobs:
    """Tests for running all jobs."""

    @patch("codetrust.jobs.retention.run_retention_job")
    @patch("codetrust.jobs.retention.run_reaper_job")
    @patch("codetrust.jobs.retention.run_sandbox_check_job")
    def test_run_all_jobs(self, mock_sandbox, mock_reaper, mock_retention) -> None:
        """Test running all jobs sequentially."""
        mock_retention.return_value = {"evidence_artifacts": 5}
        mock_reaper.return_value = {"requeued": 2}
        mock_sandbox.return_value = {"healthy": 1}

        results = run_all_jobs()

        assert "retention" in results
        assert "reaper" in results
        assert "sandbox_check" in results
        assert results["retention"]["evidence_artifacts"] == 5
        assert results["reaper"]["requeued"] == 2
        assert results["sandbox_check"]["healthy"] == 1
