"""Unit tests for reporting module (markdown, annotation batching)."""

from __future__ import annotations

import dataclasses

from codetrust.db.models.base import DimensionState
from codetrust.reporting import (
    FindingAnnotation,
    build_check_run_output,
    build_finding_annotations,
    split_annotations_into_batches,
)
from codetrust.scoring import DimensionScore, TrustScoreResult


def _ann_to_dict(ann: FindingAnnotation) -> dict:
    """Convert FindingAnnotation to dict (works with slots=True)."""
    return dataclasses.asdict(ann)


def _make_dimension(
    score: float, coverage: float = 1.0, state: DimensionState = DimensionState.EVALUATED
) -> DimensionScore:
    return DimensionScore(score=score, coverage=coverage, state=state, details={"factors": []})


def _make_trust_score_result() -> TrustScoreResult:
    return TrustScoreResult(
        trust_score=85,
        confidence_margin=5,
        score_lower=80,
        score_upper=90,
        dimensions={
            "E": _make_dimension(80.0),
            "M": _make_dimension(85.0),
            "S": _make_dimension(90.0),
            "C": _make_dimension(85.0),
            "D": _make_dimension(95.0),
        },
        breakdown={"weights": {"E": 25, "M": 20, "S": 25, "C": 20, "D": 10}},
        verified_count=2,
        high_count=1,
        medium_count=2,
        low_count=1,
    )


class TestBuildFindingAnnotations:
    """Tests for build_finding_annotations function."""

    def test_empty_findings_returns_empty_list(self) -> None:
        """Test that empty findings returns empty annotations list."""
        annotations = build_finding_annotations([])
        assert annotations == []

    def test_single_finding_creates_annotation(self) -> None:
        """Test single finding creates proper annotation."""
        findings = [
            {
                "rule_id": "TEST-001",
                "cwe_ids": ["CWE-79"],
                "severity": "HIGH",
                "mode": "PATTERN",
                "file_path": "src/test.py",
                "line_start": 10,
                "line_end": 12,
                "function_qualname": "test_func",
                "message": "XSS vulnerability",
                "snippet": "render(user_input)",
                "tool_confidence": "HIGH",
                "category": "INJECTION",
                "source": "SEMGREP",
                "verified": True,
                "llm_verdict": "TRUE_POSITIVE",
                "confidence": 0.95,
            }
        ]

        annotations = build_finding_annotations(findings)
        assert len(annotations) == 1
        ann = annotations[0]
        assert ann.path == "src/test.py"
        assert ann.start_line == 10
        assert ann.end_line == 12
        assert ann.annotation_level == "failure"  # HIGH -> failure
        assert "XSS vulnerability" in ann.message
        assert "TEST-001" in ann.message
        assert "CWE-79" in ann.message

    def test_severity_mapping_to_annotation_level(self) -> None:
        """Test severity levels map to correct annotation levels."""
        severity_tests = [
            ("CRITICAL", "failure"),
            ("HIGH", "failure"),
            ("MEDIUM", "warning"),
            ("LOW", "notice"),
            ("INFO", "notice"),
        ]

        for severity, expected_level in severity_tests:
            findings = [
                {
                    "rule_id": "TEST",
                    "cwe_ids": [],
                    "severity": severity,
                    "mode": "PATTERN",
                    "file_path": "test.py",
                    "line_start": 1,
                    "line_end": 1,
                    "function_qualname": None,
                    "message": "Test finding",
                    "snippet": "code()",
                    "tool_confidence": "MEDIUM",
                    "category": "OTHER",
                    "source": "SEMGREP",
                    "verified": False,
                    "llm_verdict": None,
                    "confidence": None,
                }
            ]
            annotations = build_finding_annotations(findings)
            assert annotations[0].annotation_level == expected_level, f"Failed for {severity}"

    def test_annotation_batching_limit_50(self) -> None:
        """Test that annotations are limited to 50 per batch."""
        # Create 60 findings
        findings = []
        for i in range(60):
            findings.append(
                {
                    "rule_id": f"TEST-{i:03d}",
                    "cwe_ids": [],
                    "severity": "MEDIUM",
                    "mode": "PATTERN",
                    "file_path": f"src/file{i}.py",
                    "line_start": i + 1,
                    "line_end": i + 1,
                    "function_qualname": None,
                    "message": f"Finding {i}",
                    "snippet": "code()",
                    "tool_confidence": "MEDIUM",
                    "category": "OTHER",
                    "source": "SEMGREP",
                    "verified": False,
                    "llm_verdict": None,
                    "confidence": None,
                }
            )

        annotations = build_finding_annotations(findings)
        # Should be capped at 50
        assert len(annotations) == 50

    def test_finding_without_line_end_uses_start_line(self) -> None:
        """Test finding with only line_start uses it for end_line too."""
        findings = [
            {
                "rule_id": "TEST-001",
                "cwe_ids": [],
                "severity": "MEDIUM",
                "mode": "PATTERN",
                "file_path": "test.py",
                "line_start": 42,
                "line_end": None,
                "function_qualname": None,
                "message": "Test finding",
                "snippet": "code()",
                "tool_confidence": "MEDIUM",
                "category": "OTHER",
                "source": "SEMGREP",
                "verified": False,
                "llm_verdict": None,
                "confidence": None,
            }
        ]

        annotations = build_finding_annotations(findings)
        assert annotations[0].start_line == 42
        assert annotations[0].end_line == 42 or annotations[0].end_line is None

    def test_annotation_includes_cwe_and_rule_id(self) -> None:
        """Test annotation message includes CWE IDs and rule ID."""
        findings = [
            {
                "rule_id": "RULE-123",
                "cwe_ids": ["CWE-79", "CWE-80"],
                "severity": "HIGH",
                "mode": "TAINT",
                "file_path": "test.py",
                "line_start": 10,
                "line_end": 10,
                "function_qualname": "handler",
                "message": "Cross-site scripting",
                "snippet": "render(input)",
                "tool_confidence": "HIGH",
                "category": "INJECTION",
                "source": "SEMGREP",
                "verified": True,
                "llm_verdict": "TRUE_POSITIVE",
                "confidence": 0.9,
            }
        ]

        annotations = build_finding_annotations(findings)
        msg = annotations[0].message
        assert "RULE-123" in msg
        assert "CWE-79" in msg
        assert "CWE-80" in msg
        assert "Cross-site scripting" in msg
        assert "TRUE_POSITIVE" in msg
        assert "90%" in msg  # confidence
        assert "Exploit probe reproduced" in msg

    def test_annotations_sorted_by_severity_then_file(self) -> None:
        """Test annotations are sorted by severity (high first) then file."""
        findings = [
            {
                "rule_id": "A",
                "severity": "LOW",
                "file_path": "a.py",
                "line_start": 1,
                "line_end": 1,
                "message": "Low",
                "snippet": "",
                "tool_confidence": "LOW",
                "category": "OTHER",
                "source": "SEMGREP",
                "verified": False,
                "llm_verdict": None,
                "confidence": None,
                "cwe_ids": [],
                "mode": "PATTERN",
            },
            {
                "rule_id": "B",
                "severity": "HIGH",
                "file_path": "b.py",
                "line_start": 1,
                "line_end": 1,
                "message": "High",
                "snippet": "",
                "tool_confidence": "HIGH",
                "category": "OTHER",
                "source": "SEMGREP",
                "verified": False,
                "llm_verdict": None,
                "confidence": None,
                "cwe_ids": [],
                "mode": "PATTERN",
            },
            {
                "rule_id": "C",
                "severity": "MEDIUM",
                "file_path": "a.py",
                "line_start": 1,
                "line_end": 1,
                "message": "Medium",
                "snippet": "",
                "tool_confidence": "MEDIUM",
                "category": "OTHER",
                "source": "SEMGREP",
                "verified": False,
                "llm_verdict": None,
                "confidence": None,
                "cwe_ids": [],
                "mode": "PATTERN",
            },
        ]

        annotations = build_finding_annotations(findings)
        # Should be sorted: HIGH, MEDIUM, LOW (by severity order)
        # Check first annotation is HIGH severity
        assert "**HIGH**" in annotations[0].message
        assert "**MEDIUM**" in annotations[1].message
        assert "**LOW**" in annotations[2].message


class TestBuildCheckRunOutput:
    """Tests for build_check_run_output function."""

    def test_build_output_with_all_fields(self) -> None:
        """Test building check run output with all fields."""
        result = _make_trust_score_result()
        annotations = [
            _ann_to_dict(
                FindingAnnotation(
                    path="test.py",
                    start_line=10,
                    end_line=10,
                    annotation_level="failure",
                    message="Test finding",
                )
            )
        ]

        output = build_check_run_output(
            trust_score_result=result,
            engine_version="0.1.0",
            rubric_version="0.1.0",
            scoring_version="0.1.0",
            gate_threshold=70,
            gate_mode="LOWER_BOUND",
            annotations=annotations,
        )

        assert "Trust Score: 85" in output.title
        assert "High Confidence" in output.summary or "Medium Confidence" in output.summary
        assert "PASS" in output.summary or "FAIL" in output.summary
        assert "Exploitability" in output.summary
        assert "Mutability" in output.summary
        assert "Security" in output.summary
        assert "Correctness" in output.summary
        assert "Dependencies" in output.summary
        assert len(output.annotations) == 1

    def test_build_output_gate_pass_lower_bound(self) -> None:
        """Test gate passes when lower bound >= threshold."""
        result = _make_trust_score_result()  # lower=80, threshold=70
        output = build_check_run_output(
            trust_score_result=result,
            engine_version="0.1.0",
            rubric_version="0.1.0",
            scoring_version="0.1.0",
            gate_threshold=70,
            gate_mode="LOWER_BOUND",
            annotations=[],
        )
        assert "✅ PASS" in output.summary

    def test_build_output_gate_fail_lower_bound(self) -> None:
        """Test gate fails when lower bound < threshold."""
        result = _make_trust_score_result()  # lower=80
        output = build_check_run_output(
            trust_score_result=result,
            engine_version="0.1.0",
            rubric_version="0.1.0",
            scoring_version="0.1.0",
            gate_threshold=90,
            gate_mode="LOWER_BOUND",
            annotations=[],
        )
        assert "❌ FAIL" in output.summary

    def test_build_output_gate_point_mode(self) -> None:
        """Test gate uses point score in POINT mode."""
        result = _make_trust_score_result()  # score=85
        output = build_check_run_output(
            trust_score_result=result,
            engine_version="0.1.0",
            rubric_version="0.1.0",
            scoring_version="0.1.0",
            gate_threshold=80,
            gate_mode="POINT",
            annotations=[],
        )
        assert "✅ PASS" in output.summary

    def test_build_output_no_gate_threshold(self) -> None:
        """Test output when no gate threshold provided."""
        result = _make_trust_score_result()
        output = build_check_run_output(
            trust_score_result=result,
            engine_version="0.1.0",
            rubric_version="0.1.0",
            scoring_version="0.1.0",
            gate_threshold=None,
            gate_mode="LOWER_BOUND",
            annotations=[],
        )
        # No gate status line should appear
        assert "Gate" not in output.summary

    def test_build_output_annotations_limited_to_50(self) -> None:
        """Test annotations limited to 50 per batch."""
        result = _make_trust_score_result()
        annotations = [
            _ann_to_dict(
                FindingAnnotation(
                    path=f"test{i}.py",
                    start_line=1,
                    end_line=1,
                    annotation_level="warning",
                    message=f"Finding {i}",
                )
            )
            for i in range(60)
        ]

        output = build_check_run_output(
            trust_score_result=result,
            engine_version="0.1.0",
            rubric_version="0.1.0",
            scoring_version="0.1.0",
            gate_threshold=70,
            gate_mode="LOWER_BOUND",
            annotations=annotations,
        )

        assert len(output.annotations) == 50


class TestSplitAnnotationsIntoBatches:
    """Tests for split_annotations_into_batches function."""

    def test_empty_list_returns_empty_batches(self) -> None:
        """Test empty list returns empty batches."""
        batches = split_annotations_into_batches([])
        assert batches == []

    def test_splits_into_batches_of_50(self) -> None:
        """Test annotations split into batches of 50."""
        annotations = [
            FindingAnnotation(
                path=f"test{i}.py", start_line=1, end_line=1, annotation_level="warning", message=f"F{i}"
            )
            for i in range(120)
        ]
        batches = split_annotations_into_batches(annotations)
        assert len(batches) == 3
        assert len(batches[0]) == 50
        assert len(batches[1]) == 50
        assert len(batches[2]) == 20

    def test_single_batch_under_limit(self) -> None:
        """Test single batch when under limit."""
        annotations = [
            FindingAnnotation(
                path=f"test{i}.py", start_line=1, end_line=1, annotation_level="warning", message=f"F{i}"
            )
            for i in range(10)
        ]
        batches = split_annotations_into_batches(annotations)
        assert len(batches) == 1
        assert len(batches[0]) == 10


if __name__ == "__main__":
    import pytest

    pytest.main([__file__, "-v"])
