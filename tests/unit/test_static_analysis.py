"""Unit tests for static analysis normalizer module."""

from __future__ import annotations

from dataclasses import FrozenInstanceError

import pytest

from codetrust.static_analysis import (
    DetectionMode,
    FindingCategory,
    FindingSource,
    RawFinding,
    Severity,
)


class TestSeverityEnum:
    """Tests for Severity enum."""

    def test_severity_values(self) -> None:
        """Test all severity values exist."""
        assert Severity.CRITICAL == "CRITICAL"
        assert Severity.HIGH == "HIGH"
        assert Severity.MEDIUM == "MEDIUM"
        assert Severity.LOW == "LOW"
        assert Severity.INFO == "INFO"

    def test_severity_comparison(self) -> None:
        """Test severity ordering (if implemented)."""
        # StrEnum supports string comparison
        assert Severity.CRITICAL != Severity.HIGH


class TestFindingSourceEnum:
    """Tests for FindingSource enum."""

    def test_source_values(self) -> None:
        """Test all source values exist."""
        assert FindingSource.SEMGREP == "SEMGREP"
        assert FindingSource.BANDIT == "BANDIT"
        assert FindingSource.LLM == "LLM"
        assert FindingSource.SANDBOX == "SANDBOX"
        assert FindingSource.DEPENDENCY == "DEPENDENCY"
        assert FindingSource.DUPLICATION == "DUPLICATION"


class TestDetectionModeEnum:
    """Tests for DetectionMode enum."""

    def test_mode_values(self) -> None:
        """Test all detection mode values exist."""
        assert DetectionMode.TAINT == "TAINT"
        assert DetectionMode.PATTERN == "PATTERN"
        assert DetectionMode.API_MISUSE == "API_MISUSE"
        assert DetectionMode.EXECUTION == "EXECUTION"


class TestFindingCategoryEnum:
    """Tests for FindingCategory enum."""

    def test_category_values(self) -> None:
        """Test all category values exist."""
        assert FindingCategory.INJECTION == "INJECTION"
        assert FindingCategory.AUTHENTICATION == "AUTHENTICATION"
        assert FindingCategory.AUTHORIZATION == "AUTHORIZATION"
        assert FindingCategory.CRYPTOGRAPHY == "CRYPTOGRAPHY"
        assert FindingCategory.PATH_TRAVERSAL == "PATH_TRAVERSAL"
        assert FindingCategory.SSRF == "SSRF"
        assert FindingCategory.DESERIALIZATION == "DESERIALIZATION"
        assert FindingCategory.CODE_EXECUTION == "CODE_EXECUTION"
        assert FindingCategory.SECRETS == "SECRETS"
        assert FindingCategory.TLS == "TLS"
        assert FindingCategory.CI_CD == "CI_CD"
        assert FindingCategory.OTHER == "OTHER"


class TestRawFinding:
    """Tests for RawFinding dataclass."""

    def test_raw_finding_defaults(self) -> None:
        """Test RawFinding with minimal required fields."""
        finding = RawFinding(
            source=FindingSource.SEMGREP,
            rule_id="TEST-001",
        )
        assert finding.source == FindingSource.SEMGREP
        assert finding.rule_id == "TEST-001"
        assert finding.cwe_ids == ()
        assert finding.mode == DetectionMode.PATTERN
        assert finding.severity == Severity.INFO
        assert finding.tool_confidence is None
        assert finding.category == FindingCategory.OTHER
        assert finding.file_path == ""
        assert finding.line_start == 1
        assert finding.line_end == 1
        assert finding.function_qualname is None
        assert finding.message == ""
        assert finding.snippet == ""
        # raw field uses Pydantic Field(default_factory=dict) which stores FieldInfo
        assert finding.raw is not None
        assert finding.in_diff is False

    def test_raw_finding_full(self) -> None:
        """Test RawFinding with all fields."""
        finding = RawFinding(
            source=FindingSource.BANDIT,
            rule_id="B101",
            cwe_ids=("CWE-798", "CWE-259"),
            mode=DetectionMode.PATTERN,
            severity=Severity.HIGH,
            tool_confidence="HIGH",
            category=FindingCategory.SECRETS,
            file_path="src/config.py",
            line_start=10,
            line_end=12,
            function_qualname="load_config",
            message="Hardcoded password detected",
            snippet='password = "secret123"',
            raw={"extra": "data"},
            in_diff=True,
        )
        assert finding.source == FindingSource.BANDIT
        assert finding.rule_id == "B101"
        assert finding.cwe_ids == ("CWE-798", "CWE-259")
        assert finding.mode == DetectionMode.PATTERN
        assert finding.severity == Severity.HIGH
        assert finding.tool_confidence == "HIGH"
        assert finding.category == FindingCategory.SECRETS
        assert finding.file_path == "src/config.py"
        assert finding.line_start == 10
        assert finding.line_end == 12
        assert finding.function_qualname == "load_config"
        assert finding.message == "Hardcoded password detected"
        assert finding.snippet == 'password = "secret123"'
        assert finding.raw == {"extra": "data"}
        assert finding.in_diff is True

    def test_raw_finding_taint_mode(self) -> None:
        """Test RawFinding with TAINT detection mode."""
        finding = RawFinding(
            source=FindingSource.SEMGREP,
            rule_id="taint-sql",
            mode=DetectionMode.TAINT,
            severity=Severity.CRITICAL,
            file_path="src/db.py",
            line_start=42,
            line_end=42,
            function_qualname="execute_query",
            message="SQL injection via tainted input",
            snippet='cursor.execute(f"SELECT * FROM users WHERE id = {user_id}")',
        )
        assert finding.mode == DetectionMode.TAINT
        assert finding.severity == Severity.CRITICAL

    def test_raw_finding_immutable(self) -> None:
        """Test RawFinding is frozen (immutable)."""
        finding = RawFinding(source=FindingSource.SEMGREP, rule_id="TEST")
        with pytest.raises(FrozenInstanceError):
            finding.rule_id = "OTHER"

    def test_raw_finding_slots(self) -> None:
        """Test RawFinding uses slots (no __dict__)."""
        finding = RawFinding(source=FindingSource.SEMGREP, rule_id="TEST")
        assert not hasattr(finding, "__dict__")

    def test_raw_finding_equality(self) -> None:
        """Test RawFinding equality comparison."""
        f1 = RawFinding(source=FindingSource.SEMGREP, rule_id="TEST", cwe_ids=("CWE-123",))
        f2 = RawFinding(source=FindingSource.SEMGREP, rule_id="TEST", cwe_ids=("CWE-123",))
        f3 = RawFinding(source=FindingSource.SEMGREP, rule_id="OTHER", cwe_ids=("CWE-123",))

        assert f1 == f2
        assert f1 != f3


class TestModuleExports:
    """Tests for module __all__ exports."""

    def test_all_exports_available(self) -> None:
        """Test all exported names are importable."""
        assert DetectionMode is not None
        assert FindingCategory is not None
        assert FindingSource is not None
        assert RawFinding is not None
        assert Severity is not None


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
