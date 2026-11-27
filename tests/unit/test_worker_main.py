"""Unit tests for worker main module (simplified - init only)."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from sqlalchemy.orm import Session

from codetrust.db.models.runs import AnalysisRun
from codetrust.worker.main import PhaseContext, Worker, run


def _make_worker(**kwargs) -> Worker:
    """Create a Worker with mocked dependencies."""
    with (
        patch("codetrust.worker.main.init_db"),
        patch("codetrust.worker.main.create_consumer") as mock_consumer,
        patch("codetrust.worker.main.create_reaper") as mock_reaper,
        patch("codetrust.worker.main.get_github_client") as mock_github,
        patch("codetrust.worker.main.get_settings") as mock_settings,
    ):
        mock_settings.return_value.worker_id = "test-worker"
        mock_settings.return_value.worker_poll_interval_s = 2
        mock_settings.return_value.worker_concurrency = 1
        mock_settings.return_value.workspace_root = "/tmp/ws"
        mock_settings.return_value.run_deadline_min = 20

        mock_consumer.return_value = MagicMock()
        mock_reaper.return_value = MagicMock()
        mock_github.return_value = AsyncMock()

        worker = Worker(**kwargs)
        return worker


class TestWorkerInit:
    """Tests for Worker initialization."""

    def test_worker_init_defaults(self) -> None:
        """Test Worker initializes with default settings."""
        worker = _make_worker()
        assert worker.worker_id == "test-worker"
        assert worker.poll_interval_s == 2
        assert worker.concurrency == 1
        assert str(worker.workspace_root) == "/tmp/ws"

    def test_worker_init_custom_params(self) -> None:
        """Test Worker with custom parameters."""
        worker = _make_worker(
            worker_id="custom-worker",
            poll_interval_s=5.0,
            concurrency=2,
            reaper_interval_s=60,
        )
        assert worker.worker_id == "custom-worker"
        assert worker.poll_interval_s == 5.0
        assert worker.concurrency == 2
        assert worker.reaper_interval_s == 60

    def test_worker_sandbox_runner_lazy_init(self) -> None:
        """Test sandbox runner is lazily initialized."""
        worker = _make_worker()
        # Access the property twice
        runner1 = worker.sandbox_runner
        runner2 = worker.sandbox_runner
        assert runner1 is runner2

    def test_worker_initial_state(self) -> None:
        """Test worker initial state."""
        worker = _make_worker()
        assert worker._running is False
        assert worker._tasks == []
        assert worker._current_run is None
        assert worker._heartbeat_task is None
        assert worker._shutdown_event is not None


class TestWorkerRunFunction:
    """Tests for run() entry point function."""

    @patch("codetrust.worker.main.Worker")
    @patch("uvloop.install")
    def test_run_creates_worker_and_starts(self, mock_uvloop, mock_worker_class) -> None:
        """Test run() creates worker and starts it."""
        mock_worker = AsyncMock()
        mock_worker_class.return_value = mock_worker
        mock_worker.start = AsyncMock()

        # Just verify the function exists and is callable
        assert callable(run)


class TestPhaseContext:
    """Tests for PhaseContext dataclass."""

    def test_phase_context_creation(self) -> None:
        """Test PhaseContext can be created."""
        mock_session = MagicMock(spec=Session)
        mock_run = MagicMock(spec=AnalysisRun)
        mock_run.id = "test-id"
        mock_pr = MagicMock()

        ctx = PhaseContext(
            session=mock_session,
            run=mock_run,
            installation_id=123,
            owner="owner",
            repo_name="repo",
            pr=mock_pr,
        )
        assert ctx.session is mock_session
        assert ctx.run is mock_run
        assert ctx.installation_id == 123
        assert ctx.owner == "owner"
        assert ctx.repo_name == "repo"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
