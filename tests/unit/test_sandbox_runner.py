"""Unit tests for the SandboxRunner class."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from codetrust.sandbox.runner import SandboxConfig, SandboxRunner, SandboxTimeoutError
from ct_agent.protocol import ResourceLimits, SandboxRequest, SandboxResult


class TestSandboxRunner:
    """Tests for the SandboxRunner class."""

    @pytest.fixture
    def mock_podman_client(self) -> MagicMock:
        """Create a mock Podman client."""
        client = MagicMock()
        client.containers.create = MagicMock(return_value=MagicMock())
        client.close = MagicMock()
        return client

    @pytest.fixture
    def sandbox_config(self) -> SandboxConfig:
        """Create a sandbox configuration for testing."""
        return SandboxConfig(
            image="codetrust-sandbox@sha256:abc123",
            docker_host="unix:///run/user/1000/podman/podman.sock",
            runtime="runc",
            seccomp_profile="/etc/codetrust/seccomp-sandbox.json",
            workspace_root=Path("/var/lib/codetrust/ws"),
            wheelhouse_root=Path("/var/lib/codetrust/wheels"),
            default_cpus=1.5,
            default_memory_mb=1024,
            default_pids=256,
            default_tmp_mb=512,
            default_nofile=1024,
            default_fsize_mb=64,
        )

    @pytest.fixture
    def runner(self, sandbox_config: SandboxConfig, mock_podman_client: MagicMock) -> SandboxRunner:
        """Create a SandboxRunner with mocked Podman client."""
        with patch("codetrust.sandbox.runner.podman.PodmanClient", return_value=mock_podman_client):
            runner = SandboxRunner(config=sandbox_config)
            runner._client = mock_podman_client
            return runner

    @pytest.fixture
    def sandbox_request(self) -> SandboxRequest:
        """Create a sample sandbox request."""
        return SandboxRequest(
            op="run-tests",
            run_id=str(uuid4()),
            workspace="/workspace",
            wheelhouse=None,
            stdin_payload={"test_targets": []},
            timeout_s=300,
            limits=ResourceLimits(
                cpus=1.5,
                memory_mb=1024,
                pids=256,
                tmp_mb=512,
                nofile=1024,
                fsize_mb=64,
            ),
            purpose="Execute tests",
        )

    def test_build_create_kwargs_security_options(
        self, runner: SandboxRunner, sandbox_request: SandboxRequest
    ) -> None:
        """Test that container creation kwargs include all security hardening options."""
        workspace_path = Path("/var/lib/codetrust/ws/test-run")
        output_path = Path("/var/lib/codetrust/ws/outputs/test-run/run-tests")

        kwargs = runner._build_create_kwargs(sandbox_request, workspace_path, output_path)

        # Verify image
        assert kwargs["image"] == "codetrust-sandbox@sha256:abc123"
        assert kwargs["command"] == ["ct-agent", "run-tests"]
        assert kwargs["working_dir"] == "/workspace"
        assert kwargs["stdin_open"] is True
        assert kwargs["tty"] is False
        assert kwargs["detach"] is True

        # Verify labels
        assert kwargs["labels"]["codetrust.op"] == "run-tests"
        assert "codetrust.nonce" in kwargs["labels"]

        # Verify security options (passed directly to containers.create)
        assert kwargs["read_only"] is True
        assert kwargs["network_mode"] == "none"
        assert kwargs["security_opt"] == [
            "no-new-privileges=true",
            "seccomp=/etc/codetrust/seccomp-sandbox.json",
        ]
        assert kwargs["cap_drop"] == ["ALL"]
        assert kwargs["user"] == "10001:10001"
        assert kwargs["runtime"] == "runc"
        assert kwargs["auto_remove"] is False

        # Verify resource limits
        assert kwargs["cpu_quota"] == 150000  # 1.5 * 100000
        assert kwargs["cpu_period"] == 100000
        assert kwargs["mem_limit"] == "1024m"
        assert kwargs["memswap_limit"] == "1024m"
        assert kwargs["pids_limit"] == 256

        # Verify ulimits (podman-py dict format)
        ulimits = kwargs["ulimits"]
        assert len(ulimits) == 2
        nofile_ulimit = next(u for u in ulimits if u["Name"] == "nofile")
        assert nofile_ulimit["Soft"] == 1024
        assert nofile_ulimit["Hard"] == 1024
        fsize_ulimit = next(u for u in ulimits if u["Name"] == "fsize")
        assert fsize_ulimit["Soft"] == 64 * 1024 * 1024
        assert fsize_ulimit["Hard"] == 64 * 1024 * 1024

        # Verify tmpfs mounts
        tmpfs = kwargs["tmpfs"]
        assert "/tmp" in tmpfs
        assert "/workspace" in tmpfs
        assert "/run" in tmpfs
        assert "noexec,nosuid,nodev" in tmpfs["/tmp"]
        assert "noexec,nosuid,nodev" in tmpfs["/workspace"]
        assert "noexec,nosuid,nodev" in tmpfs["/run"]

        # Verify volumes with SELinux labels
        volumes = kwargs["volumes"]
        assert str(workspace_path) in volumes
        assert volumes[str(workspace_path)]["mode"] == "ro,Z"
        assert str(output_path) in volumes
        assert volumes[str(output_path)]["mode"] == "rw,Z"

    def test_build_create_kwargs_environment(
        self, runner: SandboxRunner, sandbox_request: SandboxRequest
    ) -> None:
        """Test that environment variables are set correctly."""
        workspace_path = Path("/var/lib/codetrust/ws/test-run")
        output_path = Path("/var/lib/codetrust/ws/outputs/test-run/run-tests")

        kwargs = runner._build_create_kwargs(sandbox_request, workspace_path, output_path)

        env = kwargs["environment"]
        assert "CT_NONCE" in env
        assert env["SANDBOX_IMAGE_DIGEST"] == "sha256:abc123"
        assert env["PYTHONUNBUFFERED"] == "1"
        assert env["PYTHONDONTWRITEBYTECODE"] == "1"
        assert env["HOME"] == "/workspace"

    @pytest.mark.asyncio
    async def test_run_timeout(
        self, runner: SandboxRunner, sandbox_request: SandboxRequest
    ) -> None:
        """Test that timeout is handled correctly (returns TIMEOUT result)."""
        mock_container = MagicMock()
        # Make wait() raise TimeoutError when called in thread
        mock_container.wait = MagicMock(side_effect=TimeoutError)
        runner.client.containers.create.return_value = mock_container

        workspace_path = Path("/var/lib/codetrust/ws/test-run")

        with patch.object(runner, "_force_kill", new_callable=AsyncMock) as mock_force_kill:
            with patch("pathlib.Path.mkdir"):
                with patch("asyncio.get_event_loop") as mock_loop:
                    mock_loop.return_value.time.side_effect = [1000.0, 1010.0]  # 10s elapsed
                    result = await runner.run(sandbox_request, workspace_path)

            mock_force_kill.assert_called_once_with(mock_container)

        # Verify timeout result
        assert result.outcome == "TIMEOUT"
        assert result.exit_code is None
        assert result.duration_ms > 0
        assert "timed out" in result.stderr_tail.lower()

    @pytest.mark.asyncio
    async def test_run_success(
        self, runner: SandboxRunner, sandbox_request: SandboxRequest
    ) -> None:
        """Test successful sandbox execution."""
        mock_container = MagicMock()
        mock_container.wait.return_value = {"StatusCode": 0}
        mock_container.logs.side_effect = [b"stdout output", b"stderr output"]
        mock_container.remove = MagicMock()
        runner.client.containers.create.return_value = mock_container

        workspace_path = Path("/var/lib/codetrust/ws/test-run")

        with patch("pathlib.Path.mkdir"):
            with patch("asyncio.get_event_loop") as mock_loop:
                mock_loop.return_value.time.side_effect = [1000.0, 1001.5]  # start, end
                result = await runner.run(sandbox_request, workspace_path)

        assert isinstance(result, SandboxResult)
        assert result.outcome == "OK"
        assert result.exit_code == 0
        assert result.duration_ms > 0
        mock_container.remove.assert_called_once()

    @pytest.mark.asyncio
    async def test_run_oom_killed(
        self, runner: SandboxRunner, sandbox_request: SandboxRequest
    ) -> None:
        """Test OOM killed detection."""
        mock_container = MagicMock()
        mock_container.wait.return_value = {"StatusCode": 137}
        mock_container.logs.side_effect = [b"", b""]
        mock_container.remove = MagicMock()
        runner.client.containers.create.return_value = mock_container

        workspace_path = Path("/var/lib/codetrust/ws/test-run")

        with patch("pathlib.Path.mkdir"):
            with patch("asyncio.get_event_loop") as mock_loop:
                mock_loop.return_value.time.side_effect = [1000.0, 1001.5]
                result = await runner.run(sandbox_request, workspace_path)

        assert result.outcome == "OOM_KILLED"
        assert result.exit_code == 137

    @pytest.mark.asyncio
    async def test_cleanup_on_exception(
        self, runner: SandboxRunner, sandbox_request: SandboxRequest
    ) -> None:
        """Test that container is cleaned up even on exception."""
        mock_container = MagicMock()
        mock_container.wait.side_effect = Exception("Podman error")
        mock_container.remove = MagicMock()
        runner.client.containers.create.return_value = mock_container

        workspace_path = Path("/var/lib/codetrust/ws/test-run")

        with patch("pathlib.Path.mkdir"):
            with patch("asyncio.get_event_loop") as mock_loop:
                mock_loop.return_value.time.side_effect = [1000.0, 1001.5]
                with pytest.raises(Exception):
                    await runner.run(sandbox_request, workspace_path)

        # Verify cleanup was called
        mock_container.remove.assert_called_once()

    def test_generate_nonce(self, runner: SandboxRunner) -> None:
        """Test nonce generation."""
        nonce1 = runner._generate_nonce()
        nonce2 = runner._generate_nonce()

        assert len(nonce1) == 8
        assert len(nonce2) == 8
        assert nonce1 != nonce2


class TestSandboxConfig:
    """Tests for SandboxConfig dataclass."""

    def test_default_values(self) -> None:
        """Test default configuration values."""
        config = SandboxConfig(
            image="test-image",
            docker_host="unix:///test.sock",
        )

        assert config.runtime == "runc"
        assert config.seccomp_profile == "/etc/codetrust/seccomp-sandbox.json"
        assert str(config.workspace_root) == "/var/lib/codetrust/ws"
        assert str(config.wheelhouse_root) == "/var/lib/codetrust/wheels"
        assert config.default_cpus == 1.5
        assert config.default_memory_mb == 1024
        assert config.default_pids == 256
        assert config.default_tmp_mb == 512
        assert config.default_nofile == 1024
        assert config.default_fsize_mb == 64