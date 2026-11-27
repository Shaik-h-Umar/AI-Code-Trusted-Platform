"""Static analysis finding normalization for CodeTrust.

Unifies findings from Semgrep, Bandit, and other tools into a common RawFinding format.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any


class Severity(StrEnum):
    """Finding severity levels."""

    CRITICAL = "CRITICAL"
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"
    INFO = "INFO"


class FindingSource(StrEnum):
    """Source tool that produced the finding."""

    SEMGREP = "SEMGREP"
    BANDIT = "BANDIT"
    LLM = "LLM"
    SANDBOX = "SANDBOX"
    DEPENDENCY = "DEPENDENCY"
    DUPLICATION = "DUPLICATION"


class DetectionMode(StrEnum):
    """How the finding was detected."""

    TAINT = "TAINT"
    PATTERN = "PATTERN"
    API_MISUSE = "API_MISUSE"
    EXECUTION = "EXECUTION"


class FindingCategory(StrEnum):
    """High-level category of the finding."""

    INJECTION = "INJECTION"
    AUTHENTICATION = "AUTHENTICATION"
    AUTHORIZATION = "AUTHORIZATION"
    CRYPTOGRAPHY = "CRYPTOGRAPHY"
    PATH_TRAVERSAL = "PATH_TRAVERSAL"
    SSRF = "SSRF"
    DESERIALIZATION = "DESERIALIZATION"
    CODE_EXECUTION = "CODE_EXECUTION"
    SECRETS = "SECRETS"
    TLS = "TLS"
    CI_CD = "CI_CD"
    OTHER = "OTHER"


@dataclass(frozen=True, slots=True)
class RawFinding:
    """Normalized finding from any static analysis tool."""

    source: FindingSource
    rule_id: str
    cwe_ids: tuple[str, ...] = ()
    mode: DetectionMode = DetectionMode.PATTERN
    severity: Severity = Severity.INFO
    tool_confidence: str | None = None  # "HIGH" | "MEDIUM" | "LOW"
    category: FindingCategory = FindingCategory.OTHER
    file_path: str = ""
    line_start: int = 1
    line_end: int = 1
    function_qualname: str | None = None
    message: str = ""
    snippet: str = ""
    raw: dict[str, Any] = field(default_factory=dict)
    in_diff: bool = False


__all__ = [
    "DetectionMode",
    "FindingCategory",
    "FindingSource",
    "RawFinding",
    "Severity",
]
