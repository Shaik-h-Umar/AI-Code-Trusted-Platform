"""Child process execution for ct-agent."""

import os
import signal
import subprocess
import threading
from typing import IO


def run_child_process(
    argv: list[str],
    env: dict[str, str] | None = None,
    cwd: str | None = None,
    timeout_s: int = 60,
    max_output_bytes: int = 1_048_576,  # 1 MiB
) -> tuple[int, str, str, bool]:
    """
    Run a child process with output limits and timeout.

    Returns:
        (exit_code, stdout, stderr, timed_out)
    """
    if env is None:
        env = os.environ.copy()

    # Remove sensitive env vars from child
    child_env = {k: v for k, v in env.items() if k != "CT_NONCE"}

    stdout_chunks: list[bytes] = []
    stderr_chunks: list[bytes] = []
    timed_out = False

    def read_stream(stream: IO[bytes], chunks: list[bytes], size_ref: list[int], name: str) -> None:
        nonlocal timed_out
        try:
            while True:
                chunk = stream.read(8192)
                if not chunk:
                    break
                chunks.append(chunk)
                size_ref[0] += len(chunk)
                if size_ref[0] > max_output_bytes:
                    # Kill the process if output exceeds limit
                    proc.kill()
                    timed_out = True
                    break
        except Exception:
            pass

    proc = subprocess.Popen(
        argv,
        env=child_env,
        cwd=cwd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        stdin=subprocess.DEVNULL,
        start_new_session=True,
        close_fds=True,
    )

    stdout_size_ref = [0]
    stderr_size_ref = [0]

    stdout_thread = threading.Thread(
        target=read_stream, args=(proc.stdout, stdout_chunks, stdout_size_ref, "stdout")
    )
    stderr_thread = threading.Thread(
        target=read_stream, args=(proc.stderr, stderr_chunks, stderr_size_ref, "stderr")
    )

    stdout_thread.start()
    stderr_thread.start()

    try:
        proc.wait(timeout=timeout_s)
    except subprocess.TimeoutExpired:
        # Kill the entire process group
        os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        proc.wait()
        timed_out = True

    stdout_thread.join(timeout=1)
    stderr_thread.join(timeout=1)

    stdout_data = b"".join(stdout_chunks).decode("utf-8", errors="replace")
    stderr_data = b"".join(stderr_chunks).decode("utf-8", errors="replace")

    return proc.returncode, stdout_data, stderr_data, timed_out
