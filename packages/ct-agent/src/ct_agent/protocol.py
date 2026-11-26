"""Protocol dataclasses for ct-agent request/response."""

from typing import Any, Literal

from pydantic import BaseModel, Field


class ResourceLimits(BaseModel):
    cpus: float = 1.5
    memory_mb: int = 1024
    pids: int = 256
    tmp_mb: int = 512
    nofile: int = 1024
    fsize_mb: int = 64


class SandboxRequest(BaseModel):
    op: Literal["triage", "scan", "prepare", "run-tests", "mutate", "apply-patch-check"]
    run_id: str
    workspace: str
    wheelhouse: str | None = None
    stdin_payload: dict[str, Any] = Field(default_factory=dict)
    timeout_s: int
    limits: ResourceLimits = Field(default_factory=ResourceLimits)
    purpose: str = ""


class SandboxResult(BaseModel):
    outcome: Literal["OK", "TIMEOUT", "OOM_KILLED", "OUTPUT_TRUNCATED", "SANDBOX_ERROR", "PROTOCOL_ERROR"]
    exit_code: int | None
    duration_ms: int
    result: dict[str, Any] | None
    stdout_tail: str
    stderr_tail: str
    image_digest: str
