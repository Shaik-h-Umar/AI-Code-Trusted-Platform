"""Unit tests for jobs CLI."""

from __future__ import annotations

from unittest.mock import patch

from click.testing import CliRunner

from codetrust.jobs.cli import cli


class TestJobsCLI:
    """Tests for jobs CLI commands."""

    def setup_method(self) -> None:
        self.runner = CliRunner()

    @patch("codetrust.jobs.cli.run_retention_job")
    def test_retention_command_success(self, mock_retention) -> None:
        """Test retention command succeeds."""
        mock_retention.return_value = {"evidence_artifacts": 5, "findings": 3}

        result = self.runner.invoke(cli, ["retention"])

        assert result.exit_code == 0
        assert "evidence_artifacts: 5 rows purged" in result.output
        assert "findings: 3 rows purged" in result.output
        mock_retention.assert_called_once()

    @patch("codetrust.jobs.cli.run_retention_job")
    def test_retention_command_failure(self, mock_retention) -> None:
        """Test retention command fails with exception."""
        mock_retention.side_effect = Exception("DB error")

        result = self.runner.invoke(cli, ["retention"])

        assert result.exit_code == 1

    @patch("codetrust.jobs.cli.run_reaper_job")
    def test_reap_command_success(self, mock_reaper) -> None:
        """Test reap command succeeds."""
        mock_reaper.return_value = {"requeued": 2, "failed": 1}

        result = self.runner.invoke(cli, ["reap"])

        assert result.exit_code == 0
        assert "requeued: 2" in result.output
        assert "failed: 1" in result.output
        mock_reaper.assert_called_once()

    @patch("codetrust.jobs.cli.run_reaper_job")
    def test_reap_command_failure(self, mock_reaper) -> None:
        """Test reap command fails with exception."""
        mock_reaper.side_effect = Exception("DB error")

        result = self.runner.invoke(cli, ["reap"])

        assert result.exit_code == 1

    @patch("codetrust.jobs.cli.run_sandbox_check_job")
    def test_check_sandbox_command_success(self, mock_sandbox) -> None:
        """Test check-sandbox command succeeds."""
        mock_sandbox.return_value = {"healthy": 1, "orphan_containers_cleaned": 0}

        result = self.runner.invoke(cli, ["check-sandbox"])

        assert result.exit_code == 0
        assert "healthy: 1" in result.output
        assert "orphan_containers_cleaned: 0" in result.output
        mock_sandbox.assert_called_once()

    @patch("codetrust.jobs.cli.run_sandbox_check_job")
    def test_check_sandbox_command_failure(self, mock_sandbox) -> None:
        """Test check-sandbox command fails with exception."""
        mock_sandbox.side_effect = Exception("Podman error")

        result = self.runner.invoke(cli, ["check-sandbox"])

        assert result.exit_code == 1

    @patch("codetrust.jobs.cli.run_all_jobs")
    def test_all_command_success(self, mock_all) -> None:
        """Test all command succeeds."""
        mock_all.return_value = {
            "retention": {"evidence_artifacts": 5},
            "reaper": {"requeued": 2},
            "sandbox_check": {"healthy": 1},
        }

        result = self.runner.invoke(cli, ["all"])

        assert result.exit_code == 0
        assert "retention:" in result.output
        assert "reaper:" in result.output
        assert "sandbox_check:" in result.output
        mock_all.assert_called_once()

    @patch("codetrust.jobs.cli.run_all_jobs")
    def test_all_command_failure(self, mock_all) -> None:
        """Test all command fails with exception."""
        mock_all.side_effect = Exception("Error")

        result = self.runner.invoke(cli, ["all"])

        assert result.exit_code == 1

    def test_cli_help(self) -> None:
        """Test CLI help output."""
        result = self.runner.invoke(cli, ["--help"])

        assert result.exit_code == 0
        assert "CodeTrust maintenance jobs CLI" in result.output
        assert "retention" in result.output
        assert "reap" in result.output
        assert "check-sandbox" in result.output
        assert "all" in result.output

    def test_retention_help(self) -> None:
        """Test retention command help."""
        result = self.runner.invoke(cli, ["retention", "--help"])

        assert result.exit_code == 0
        assert "Run the nightly retention purge job" in result.output

    def test_reap_help(self) -> None:
        """Test reap command help."""
        result = self.runner.invoke(cli, ["reap", "--help"])

        assert result.exit_code == 0
        assert "Run the worker reaper job" in result.output

    def test_check_sandbox_help(self) -> None:
        """Test check-sandbox command help."""
        result = self.runner.invoke(cli, ["check-sandbox", "--help"])

        assert result.exit_code == 0
        assert "Check sandbox health" in result.output

    def test_all_help(self) -> None:
        """Test all command help."""
        result = self.runner.invoke(cli, ["all", "--help"])

        assert result.exit_code == 0
        assert "Run all maintenance jobs sequentially" in result.output
