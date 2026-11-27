"""Rootless Podman sandbox runner for CodeTrust.

Provides a secure async interface to run ephemeral containers with strict hardening:
- Read-only root filesystem with bounded tmpfs mounts
- No network access by default
- Dropped capabilities, no-new-privileges, non-root user
- Resource limits (CPU, memory, PIDs, file size)
- SELinux labels for volume mounts
- Guaranteed cleanup with timeout enforcement
"""

from __future__ import annotations

import asyncio
import json
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

import podman
import structlog
from ct_agent.protocol import SandboxRequest, SandboxResult

from codetrust.config import get_settings

if TYPE_CHECKING:
    from podman.models.containers import Container as PodmanContainer  # type: ignore[import-not-found]
else:
    PodmanContainer = Any

logger = structlog.get_logger(__name__)


@dataclass
class SandboxConfig:
    """Configuration for sandbox execution."""

    image: str
    docker_host: str
    runtime: str = "runc"
    seccomp_profile: str = "/etc/codetrust/seccomp-sandbox.json"
    workspace_root: Path = Path("/var/lib/codetrust/ws")
    wheelhouse_root: Path = Path("/var/lib/codetrust/wheels")
    default_cpus: float = 1.5
    default_memory_mb: int = 1024
    default_pids: int = 256
    default_tmp_mb: int = 512
    default_nofile: int = 1024
    default_fsize_mb: int = 64
    max_clone_bytes: int = 209715200  # 200 MB
    max_workspace_files: int = 20000


class SandboxError(Exception):
    """Raised when sandbox operations fail."""

    pass


class SandboxTimeoutError(SandboxError):
    """Raised when sandbox execution times out."""

    pass


class SandboxRunner:
    """Async runner for rootless Podman sandbox containers."""

    def __init__(self, config: SandboxConfig | None = None):
        self.config = config or self._load_config()
        self._client: podman.PodmanClient | None = None
        self._nonce = str(uuid.uuid4())[:8]

    def _load_config(self) -> SandboxConfig:
        """Load configuration from settings."""
        settings = get_settings()
        return SandboxConfig(
            image=settings.sandbox_image,
            docker_host=settings.sandbox_docker_host,
            runtime=settings.sandbox_runtime,
            seccomp_profile=settings.sandbox_seccomp_profile,
            workspace_root=Path(settings.workspace_root),
            wheelhouse_root=Path(settings.wheelhouse_root),
            default_cpus=settings.sandbox_cpus,
            default_memory_mb=settings.sandbox_memory_mb,
            default_pids=settings.sandbox_pids,
            max_clone_bytes=settings.max_clone_bytes,
            max_workspace_files=settings.max_workspace_files,
        )

    @property
    def client(self) -> podman.PodmanClient:
        """Get or create Podman client."""
        if self._client is None:
            self._client = podman.PodmanClient(base_url=self.config.docker_host)
        return self._client

    async def close(self) -> None:
        """Close the Podman client."""
        if self._client:
            self._client.close()  # type: ignore[no-untyped-call]
            self._client = None

    def _generate_nonce(self) -> str:
        """Generate a unique nonce for this execution."""
        self._nonce = str(uuid.uuid4())[:8]
        return self._nonce

    def _build_create_kwargs(
        self,
        request: SandboxRequest,
        workspace_path: Path,
        output_path: Path,
        wheelhouse_path: Path | None = None,
    ) -> dict[str, Any]:
        """Build Podman container creation arguments with full hardening."""
        limits = request.limits

        # Build volume mounts with SELinux labels
        volumes = {
            str(workspace_path): {"bind": request.workspace, "mode": "ro,Z"},
            str(output_path): {"bind": "/output", "mode": "rw,Z"},
        }
        if wheelhouse_path and wheelhouse_path.exists():
            volumes[str(wheelhouse_path)] = {"bind": request.wheelhouse or "/wheelhouse", "mode": "ro,Z"}

        # tmpfs mounts for writable directories
        tmpfs = {
            "/tmp": f"size={limits.tmp_mb}m,mode=1777,noexec,nosuid,nodev",  # noqa: S108
            "/workspace": f"size={limits.tmp_mb}m,mode=0700,noexec,nosuid,nodev",
            "/run": f"size={limits.tmp_mb}m,mode=1777,noexec,nosuid,nodev",
        }

        # Environment variables for the container
        image_digest = self.config.image.split("@")[-1] if "@" in self.config.image else "unknown"
        env = {
            "CT_NONCE": self._nonce,
            "SANDBOX_IMAGE_DIGEST": image_digest,
            "PYTHONUNBUFFERED": "1",
            "PYTHONDONTWRITEBYTECODE": "1",
            "HOME": "/workspace",
        }

        # Security options
        security_opt = [
            "no-new-privileges=true",
            f"seccomp={self.config.seccomp_profile}",
        ]

        # Capability drops - drop ALL and only add what's absolutely needed
        cap_drop = ["ALL"]

        # Ulimits as dicts (podman-py format)
        ulimits = [
            {"Name": "nofile", "Soft": limits.nofile, "Hard": limits.nofile},
            {"Name": "fsize", "Soft": limits.fsize_mb * 1024 * 1024, "Hard": limits.fsize_mb * 1024 * 1024},
        ]

        # Build kwargs for podman-py's containers.create() directly
        return {
            "image": self.config.image,
            "command": ["ct-agent", request.op],
            "environment": env,
            "volumes": volumes,
            "working_dir": request.workspace,
            "stdin_open": True,
            "tty": False,
            "detach": True,
            "labels": {
                "codetrust.run_id": request.run_id,
                "codetrust.op": request.op,
                "codetrust.nonce": self._nonce,
            },
            # Filesystem
            "read_only": True,
            "tmpfs": tmpfs,
            # Network
            "network_mode": "none",
            # Security
            "security_opt": security_opt,
            "cap_drop": cap_drop,
            "user": "10001:10001",  # sandbox user from Dockerfile
            # Resource limits
            "cpu_quota": int(limits.cpus * 100000),
            "cpu_period": 100000,
            "mem_limit": f"{limits.memory_mb}m",
            "memswap_limit": f"{limits.memory_mb}m",
            "pids_limit": limits.pids,
            "ulimits": ulimits,
            # Runtime
            "runtime": self.config.runtime,
            # Auto-remove is handled manually for cleanup guarantees
            "auto_remove": False,
        }

    OOM_KILL_EXIT_CODE = 137
    _MAX_OUTPUT_TAIL = 10000  # 10KB tail

    async def run(
        self,
        request: SandboxRequest,
        workspace_path: Path,
        stdin_payload: dict[str, Any] | None = None,
    ) -> SandboxResult:
        """
        Run a sandboxed operation.

        Args:
            request: The sandbox request with operation and limits
            workspace_path: Path to the workspace directory (mounted read-only)
            stdin_payload: Optional JSON payload to pass via stdin

        Returns:
            SandboxResult with outcome and execution details
        """
        self._generate_nonce()

        # Create output directory for results
        output_path = self.config.workspace_root / "outputs" / request.run_id / request.op
        output_path.mkdir(parents=True, exist_ok=True)

        # Determine wheelhouse path
        wheelhouse_path = None
        if request.wheelhouse:
            wheelhouse_path = self.config.wheelhouse_root / request.wheelhouse

        # Build container creation kwargs
        create_kwargs = self._build_create_kwargs(request, workspace_path, output_path, wheelhouse_path)

        # Build environment for result parsing
        image_digest = self.config.image.split("@")[-1] if "@" in self.config.image else "unknown"
        env = {
            "SANDBOX_IMAGE_DIGEST": image_digest,
        }

        container = None
        start_time = asyncio.get_event_loop().time()

        try:
            logger.info(
                "sandbox_start",
                run_id=request.run_id,
                op=request.op,
                nonce=self._nonce,
                image=self.config.image,
            )

            # Create container
            container = self.client.containers.create(**create_kwargs)

            # Write stdin payload to a file that will be passed via stdin
            stdin_file = output_path / "stdin.json"
            if stdin_payload:
                stdin_file.write_text(json.dumps(stdin_payload))

            # Start container with stdin
            if stdin_payload:
                with stdin_file.open("rb") as f:
                    container.start(stdin=True, stream=True, socket=f)
            else:
                container.start()

            # Wait for completion with timeout
            exit_code = await self._wait_container(container, request.timeout_s, start_time)
            if exit_code is None:  # Timeout
                duration_ms = int((asyncio.get_event_loop().time() - start_time) * 1000)
                return SandboxResult(
                    outcome="TIMEOUT",
                    exit_code=None,
                    duration_ms=duration_ms,
                    result=None,
                    stdout_tail="",
                    stderr_tail=f"Execution timed out after {request.timeout_s}s",
                    image_digest=env.get("SANDBOX_IMAGE_DIGEST", "unknown"),
                )

            # Get logs
            stdout, stderr = self._get_container_logs(container)

            duration_ms = int((asyncio.get_event_loop().time() - start_time) * 1000)

            # Parse result from stdout (look for @@CT:nonce@@ framing)
            result_data, outcome = self._parse_result(stdout)

            # Check for OOM kill
            if exit_code == self.OOM_KILL_EXIT_CODE:
                outcome = "OOM_KILLED"

            # Truncate output if needed
            stdout_tail, stderr_tail, outcome = self._truncate_output(stdout, stderr, outcome)

            logger.info(
                "sandbox_complete",
                run_id=request.run_id,
                op=request.op,
                nonce=self._nonce,
                outcome=outcome,
                exit_code=exit_code,
                duration_ms=duration_ms,
            )

            return SandboxResult(
                outcome=outcome,
                exit_code=exit_code if exit_code != -1 else None,
                duration_ms=duration_ms,
                result=result_data.get("result") if result_data else None,
                stdout_tail=stdout_tail,
                stderr_tail=stderr_tail,
                image_digest=env.get("SANDBOX_IMAGE_DIGEST", "unknown"),
            )

        except podman.errors.ImageNotFound as e:
            raise SandboxError(f"Sandbox image not found: {self.config.image}") from e
        except podman.errors.APIError as e:
            raise SandboxError(f"Podman API error: {e}") from e
        except Exception as e:
            logger.exception("sandbox_error", run_id=request.run_id, op=request.op, error=str(e))
            raise SandboxError(f"Sandbox execution failed: {e}") from e
        finally:
            # Guaranteed cleanup
            if container:
                await self._cleanup_container(container)

    async def _wait_container(
        self, container: PodmanContainer, timeout_s: int, start_time: float
    ) -> int | None:
        """Wait for container completion with timeout. Returns exit code or None if timeout."""
        try:
            exit_code_raw: Any = await asyncio.wait_for(
                asyncio.to_thread(container.wait),
                timeout=timeout_s,
            )
            exit_code = (
                exit_code_raw.get("StatusCode", -1) if isinstance(exit_code_raw, dict) else exit_code_raw
            )
            return int(exit_code) if exit_code is not None else -1
        except TimeoutError:
            logger.warning("sandbox_timeout", run_id="unknown", op="unknown", nonce=self._nonce)
            await self._force_kill(container)
            return None

    def _get_container_logs(self, container: PodmanContainer) -> tuple[str, str]:
        """Get stdout and stderr from container."""
        stdout_bytes = container.logs(stdout=True, stderr=False)
        stderr_bytes = container.logs(stdout=False, stderr=True)

        stdout = stdout_bytes.decode("utf-8", errors="replace") if stdout_bytes else ""
        stderr = stderr_bytes.decode("utf-8", errors="replace") if stderr_bytes else ""
        return stdout, stderr

    def _parse_result(self, stdout: str) -> tuple[dict[str, Any] | None, str]:
        """Parse result from stdout looking for @@CT:nonce@@ framing."""
        result_data = None
        outcome = "OK"
        if stdout:
            for line in stdout.splitlines():
                if line.startswith(f"@@CT:{self._nonce}@@"):
                    try:
                        result_json = line[len(f"@@CT:{self._nonce}@@") :]
                        result_data = json.loads(result_json)
                        outcome = result_data.get("outcome", "OK")
                    except Exception as e:
                        logger.warning("sandbox_result_parse_error", error=str(e))
                        outcome = "PROTOCOL_ERROR"
                    break
        return result_data, outcome

    def _truncate_output(self, stdout: str, stderr: str, outcome: str) -> tuple[str, str, str]:
        """Truncate output if it exceeds max tail size."""
        stdout_tail = stdout[-self._MAX_OUTPUT_TAIL :] if len(stdout) > self._MAX_OUTPUT_TAIL else stdout
        stderr_tail = stderr[-self._MAX_OUTPUT_TAIL :] if len(stderr) > self._MAX_OUTPUT_TAIL else stderr

        if len(stdout) > self._MAX_OUTPUT_TAIL or len(stderr) > self._MAX_OUTPUT_TAIL:
            outcome = "OUTPUT_TRUNCATED"
        return stdout_tail, stderr_tail, outcome

    async def _force_kill(self, container: PodmanContainer) -> None:
        """Force kill a container."""
        try:
            container.kill(signal="KILL")
            await asyncio.sleep(0.5)
            container.remove(force=True)
        except Exception as e:
            logger.warning("force_kill_failed", error=str(e))

    async def _cleanup_container(self, container: PodmanContainer) -> None:
        """Clean up container with guaranteed removal."""
        try:
            container.remove(force=True)
        except Exception as e:
            logger.warning("container_cleanup_failed", error=str(e))

    def healthcheck(self) -> bool:
        """Check if sandbox runtime (Podman/Docker) is available and responsive."""
        try:
            client = podman.PodmanClient(base_url=self.config.docker_host)
            client.ping()
            client.close()  # type: ignore[no-untyped-call]
            return True
        except Exception:
            return False


async def create_sandbox_runner() -> SandboxRunner:
    """Factory function to create a SandboxRunner with settings."""
    return SandboxRunner()
