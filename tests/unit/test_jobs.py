"""Unit tests for maintenance jobs."""

from __future__ import annotations

from datetime import datetime, timedelta
from unittest.mock import MagicMock, patch

from codetrust.jobs.retention import (
    purge_old_evidence_artifacts,
    purge_old_findings,
    run_all_jobs,
    run_reaper_job,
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


class TestReaperJob:
    """Tests for reaper job."""

    @patch("codetrust.jobs.retention.get_session_factory")
    def test_run_reaper_job_no_stale_runs(self, mock_session_factory) -> None:
        """Test reaper job with no stale runs."""
        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = []
        mock_session_factory.return_value.return_value = mock_session
        mock_session.__enter__.return_value = mock_session

        results = run_reaper_job()
        assert results["requeued"] == 0
        assert results["failed"] == 0


class TestSandboxCheckJob:
    """Tests for sandbox check job."""

    def test_run_sandbox_check_job(self) -> None:
        """Test sandbox check job runs without error (integration test)."""
        # This is an integration-style test that requires podman
        # In unit tests, we just verify the function exists and returns expected structure

        # The function will try to connect to podman, which may not be available
        # We just verify it returns the expected structure
        results = run_sandbox_check_job()
        assert "healthy" in results
        assert "orphan_containers_cleaned" in results
        assert isinstance(results["healthy"], int)
        assert isinstance(results["orphan_containers_cleaned"], int)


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
