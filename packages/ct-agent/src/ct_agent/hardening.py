"""Process hardening for ct-agent."""

import os
import resource
import signal

try:
    import prctl  # type: ignore[import-not-found]

    HAS_PRCTL = True
except ImportError:
    HAS_PRCTL = False


def harden_process() -> None:
    """Apply process hardening measures."""
    # Set PR_SET_DUMPABLE = 0 to prevent ptrace attachment
    if HAS_PRCTL:
        try:
            prctl.set_dumpable(False)
        except Exception:
            pass

    # Set PR_SET_NO_NEW_PRIVS = 1
    if HAS_PRCTL:
        try:
            prctl.set_no_new_privs(True)
        except Exception:
            pass

    # Set resource limits
    # CPU time (soft/hard) - 5 minutes
    resource.setrlimit(resource.RLIMIT_CPU, (300, 300))
    # File size limit - 64 MB
    resource.setrlimit(resource.RLIMIT_FSIZE, (64 * 1024 * 1024, 64 * 1024 * 1024))
    # Max processes
    resource.setrlimit(resource.RLIMIT_NPROC, (512, 512))
    # Max open files
    resource.setrlimit(resource.RLIMIT_NOFILE, (1024, 1024))
    # Core dump size = 0
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))

    # Ignore some signals
    signal.signal(signal.SIGPIPE, signal.SIG_IGN)

    # Scrub sensitive environment variables
    sensitive_vars = ["CT_NONCE", "LLM_API_KEY", "GITHUB_TOKEN", "DATABASE_URL"]
    for var in sensitive_vars:
        if var in os.environ:
            # Keep CT_NONCE for the agent to use, but remove others
            if var != "CT_NONCE":
                del os.environ[var]
