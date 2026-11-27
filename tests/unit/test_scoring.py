"""Unit tests for Trust Score calculation and confidence intervals."""

from __future__ import annotations

import pytest

from codetrust.db.models.base import DimensionState
from codetrust.scoring import (
    DIMENSION_WEIGHTS,
    DimensionScore,
    TrustScoreResult,
    calculate_trust_score,
)


class TestCalculateTrustScore:
    """Tests for the calculate_trust_score function."""

    def test_perfect_score_all_phases_complete(self) -> None:
        """Test perfect score when all phases complete with no findings."""
        result = calculate_trust_score(
            static_findings=[],
            tests_run=100,
            tests_passed=100,
            tests_failed=0,
            coverage=1.0,
            mutation_score=1.0,
            mutants_killed=100,
            mutants_total=100,
            probe_results=[],
            sandbox_outcome="OK",
            dep_findings=[],
            static_scanning_done=True,
            mutation_testing_done=True,
            sandbox_executing_done=True,
            dependency_scanning_done=True,
        )

        assert result.trust_score == 100
        assert result.confidence_margin == 0
        assert result.score_lower == 100
        assert result.score_upper == 100

    def test_score_with_static_findings(self) -> None:
        """Test score reduction with static findings after triage."""
        result = calculate_trust_score(
            static_findings=[
                {
                    "rule_id": "TEST-001",
                    "cwe_ids": ["CWE-79"],
                    "severity": "HIGH",
                    "mode": "PATTERN",
                    "file_path": "test.py",
                    "line_start": 10,
                    "line_end": 10,
                    "function_qualname": "test_func",
                    "message": "XSS vulnerability",
                    "snippet": "render(user_input)",
                    "tool_confidence": "HIGH",
                    "category": "INJECTION",
                    "source": "SEMGREP",
                    "verified": False,
                    "llm_verdict": None,
                    "confidence": None,
                },
            ],
            tests_run=100,
            tests_passed=100,
            tests_failed=0,
            coverage=1.0,
            mutation_score=1.0,
            mutants_killed=100,
            mutants_total=100,
            probe_results=[],
            sandbox_outcome="OK",
            dep_findings=[],
            static_scanning_done=True,
            mutation_testing_done=True,
            sandbox_executing_done=True,
            dependency_scanning_done=True,
        )

        # HIGH finding = 25 penalty, so S dimension = 75
        # Weighted: E=100, M=100, S=75, C=100, D=100
        # Score = (100*25 + 100*20 + 75*25 + 100*20 + 100*10) / 100 = 93.75 -> 94
        assert result.trust_score < 100
        assert result.dimensions["S"].score == 75.0

    def test_score_with_critical_finding(self) -> None:
        """Test score with CRITICAL finding (40 penalty)."""
        result = calculate_trust_score(
            static_findings=[
                {
                    "rule_id": "TEST-002",
                    "cwe_ids": ["CWE-89"],
                    "severity": "CRITICAL",
                    "mode": "TAINT",
                    "file_path": "test.py",
                    "line_start": 10,
                    "line_end": 10,
                    "function_qualname": "test_func",
                    "message": "SQL injection",
                    "snippet": "query(user_input)",
                    "tool_confidence": "HIGH",
                    "category": "INJECTION",
                    "source": "SEMGREP",
                    "verified": True,
                    "llm_verdict": "TRUE_POSITIVE",
                    "confidence": 0.95,
                },
            ],
            tests_run=100,
            tests_passed=100,
            tests_failed=0,
            coverage=1.0,
            mutation_score=1.0,
            mutants_killed=100,
            mutants_total=100,
            probe_results=[],
            sandbox_outcome="OK",
            dep_findings=[],
            static_scanning_done=True,
            mutation_testing_done=True,
            sandbox_executing_done=True,
            dependency_scanning_done=True,
        )

        # CRITICAL = 40 penalty, S dimension = 60
        assert result.dimensions["S"].score == 60.0
        assert result.verified_count == 1
        assert result.high_count == 1  # CRITICAL counted as HIGH

    def test_confidence_interval_when_phase_unavailable(self) -> None:
        """Test confidence margin increases when phases are unavailable."""
        result = calculate_trust_score(
            static_findings=[],
            tests_run=0,
            tests_passed=0,
            tests_failed=0,
            coverage=0.0,
            mutation_score=None,
            mutants_killed=0,
            mutants_total=0,
            probe_results=[],
            sandbox_outcome=None,
            dep_findings=[],
            static_scanning_done=False,
            mutation_testing_done=False,
            sandbox_executing_done=False,
            dependency_scanning_done=False,
        )

        # All dimensions UNAVAILABLE = base 50 + 15 uncertainty each = 5*15 = 75 capped at 30
        assert result.confidence_margin == 30
        assert result.score_lower == 20  # 50 - 30
        assert result.score_upper == 80  # 50 + 30

    def test_confidence_interval_partial_unavailable(self) -> None:
        """Test confidence margin with some phases unavailable."""
        result = calculate_trust_score(
            static_findings=[],
            tests_run=100,
            tests_passed=100,
            tests_failed=0,
            coverage=1.0,
            mutation_score=None,
            mutants_killed=0,
            mutants_total=0,
            probe_results=[],
            sandbox_outcome="OK",
            dep_findings=[],
            static_scanning_done=True,
            mutation_testing_done=False,  # Unavailable
            sandbox_executing_done=True,
            dependency_scanning_done=True,
        )

        # M dimension unavailable: +15 margin + low coverage (0.0) = +5 -> total 20
        # Others evaluated with high coverage: +0
        assert result.confidence_margin == 20

    def test_low_coverage_increases_uncertainty(self) -> None:
        """Test low coverage adds to confidence margin."""
        result = calculate_trust_score(
            static_findings=[],
            tests_run=10,
            tests_passed=10,
            tests_failed=0,
            coverage=0.3,  # Low coverage
            mutation_score=1.0,
            mutants_killed=100,
            mutants_total=100,
            probe_results=[],
            sandbox_outcome="OK",
            dep_findings=[],
            static_scanning_done=True,
            mutation_testing_done=True,
            sandbox_executing_done=True,
            dependency_scanning_done=True,
        )

        # Low coverage (< 0.5) adds 5 to margin
        assert result.confidence_margin >= 5

    def test_sandbox_timeout_reduces_exploitability(self) -> None:
        """Test sandbox TIMEOUT reduces E dimension score."""
        result = calculate_trust_score(
            static_findings=[],
            tests_run=100,
            tests_passed=100,
            tests_failed=0,
            coverage=1.0,
            mutation_score=1.0,
            mutants_killed=100,
            mutants_total=100,
            probe_results=[],
            sandbox_outcome="TIMEOUT",
            dep_findings=[],
            static_scanning_done=True,
            mutation_testing_done=True,
            sandbox_executing_done=True,
            dependency_scanning_done=True,
        )

        # TIMEOUT = -10 penalty on E dimension
        assert result.dimensions["E"].score == 90.0

    def test_probe_reproduction_reduces_exploitability(self) -> None:
        """Test reproduced exploit probes reduce E dimension significantly."""
        result = calculate_trust_score(
            static_findings=[],
            tests_run=100,
            tests_passed=100,
            tests_failed=0,
            coverage=1.0,
            mutation_score=1.0,
            mutants_killed=100,
            mutants_total=100,
            probe_results=[
                {"reproduced": True},
                {"reproduced": True},
                {"reproduced": False},
            ],
            sandbox_outcome="OK",
            dep_findings=[],
            static_scanning_done=True,
            mutation_testing_done=True,
            sandbox_executing_done=True,
            dependency_scanning_done=True,
        )

        # 2/3 probes reproduced = 66% * 40 = ~26.7 penalty
        # E score = 100 - 26.7 = 73.3
        assert result.dimensions["E"].score < 80
        assert result.dimensions["E"].details["probes_reproduced"] == 2
        assert result.dimensions["E"].details["probes_total"] == 3

    def test_mutation_score_calculates_mutability(self) -> None:
        """Test mutation score directly calculates M dimension."""
        result = calculate_trust_score(
            static_findings=[],
            tests_run=100,
            tests_passed=100,
            tests_failed=0,
            coverage=1.0,
            mutation_score=0.85,
            mutants_killed=85,
            mutants_total=100,
            probe_results=[],
            sandbox_outcome="OK",
            dep_findings=[],
            static_scanning_done=True,
            mutation_testing_done=True,
            sandbox_executing_done=True,
            dependency_scanning_done=True,
        )

        # mutation_score 0.85 -> base 85, +5 coverage bonus = 90
        assert result.dimensions["M"].score == 90.0

    def test_no_mutation_testing_uses_coverage_proxy(self) -> None:
        """Test mutability uses coverage proxy when no mutation testing."""
        result = calculate_trust_score(
            static_findings=[],
            tests_run=100,
            tests_passed=100,
            tests_failed=0,
            coverage=0.7,
            mutation_score=None,
            mutants_killed=0,
            mutants_total=0,
            probe_results=[],
            sandbox_outcome="OK",
            dep_findings=[],
            static_scanning_done=True,
            mutation_testing_done=False,
            sandbox_executing_done=True,
            dependency_scanning_done=True,
        )

        # No mutation testing: score = coverage * 80 = 56, but M unavailable
        assert result.dimensions["M"].state == DimensionState.UNAVAILABLE
        assert result.dimensions["M"].score == 50.0

    def test_dependency_findings_reduce_d_score(self) -> None:
        """Test dependency findings reduce D dimension."""
        result = calculate_trust_score(
            static_findings=[],
            tests_run=100,
            tests_passed=100,
            tests_failed=0,
            coverage=1.0,
            mutation_score=1.0,
            mutants_killed=100,
            mutants_total=100,
            probe_results=[],
            sandbox_outcome="OK",
            dep_findings=[
                {"severity": "HIGH"},
                {"severity": "MEDIUM"},
            ],
            static_scanning_done=True,
            mutation_testing_done=True,
            sandbox_executing_done=True,
            dependency_scanning_done=True,
        )

        # HIGH=20, MEDIUM=10 -> total 30 penalty, D = 70
        assert result.dimensions["D"].score == 70.0

    def test_false_positive_suppression_low_finding(self) -> None:
        """Test LOW findings suppressed by LLM with high confidence."""
        result = calculate_trust_score(
            static_findings=[
                {
                    "rule_id": "TEST-003",
                    "cwe_ids": [],
                    "severity": "LOW",
                    "mode": "PATTERN",
                    "file_path": "test.py",
                    "line_start": 10,
                    "line_end": 10,
                    "function_qualname": None,
                    "message": "False positive",
                    "snippet": "safe_code()",
                    "tool_confidence": "LOW",
                    "category": "OTHER",
                    "source": "SEMGREP",
                    "verified": False,
                    "llm_verdict": "FALSE_POSITIVE",
                    "confidence": 0.9,  # Above 0.85 threshold
                },
            ],
            tests_run=100,
            tests_passed=100,
            tests_failed=0,
            coverage=1.0,
            mutation_score=1.0,
            mutants_killed=100,
            mutants_total=100,
            probe_results=[],
            sandbox_outcome="OK",
            dep_findings=[],
            static_scanning_done=True,
            mutation_testing_done=True,
            sandbox_executing_done=True,
            dependency_scanning_done=True,
        )

        # LOW finding with FALSE_POSITIVE >= 0.85 should be suppressed in scoring
        # (low_count still reflects raw findings, but dimension score is unaffected)
        assert result.dimensions["S"].score == 100.0
        assert "Suppressed LOW finding" in str(result.dimensions["S"].details["factors"])


class TestDimensionWeights:
    """Tests for dimension weight constants."""

    def test_weights_sum_to_100(self) -> None:
        """Verify dimension weights sum to 100."""
        assert sum(DIMENSION_WEIGHTS.values()) == 100

    def test_all_dimensions_present(self) -> None:
        """Verify all 5 dimensions have weights."""
        assert set(DIMENSION_WEIGHTS.keys()) == {"E", "M", "S", "C", "D"}


class TestTrustScoreResult:
    """Tests for TrustScoreResult dataclass."""

    def test_result_contains_all_fields(self) -> None:
        """Verify TrustScoreResult has all expected fields."""
        result = calculate_trust_score(
            static_findings=[],
            tests_run=10,
            tests_passed=10,
            tests_failed=0,
            coverage=1.0,
            mutation_score=1.0,
            mutants_killed=10,
            mutants_total=10,
            probe_results=[],
            sandbox_outcome="OK",
            dep_findings=[],
            static_scanning_done=True,
            mutation_testing_done=True,
            sandbox_executing_done=True,
            dependency_scanning_done=True,
        )

        assert isinstance(result, TrustScoreResult)
        assert hasattr(result, "trust_score")
        assert hasattr(result, "confidence_margin")
        assert hasattr(result, "score_lower")
        assert hasattr(result, "score_upper")
        assert hasattr(result, "dimensions")
        assert hasattr(result, "breakdown")
        assert hasattr(result, "verified_count")
        assert hasattr(result, "high_count")
        assert hasattr(result, "medium_count")
        assert hasattr(result, "low_count")

    def test_dimensions_have_correct_structure(self) -> None:
        """Verify each dimension has score, coverage, state, details."""
        result = calculate_trust_score(
            static_findings=[],
            tests_run=10,
            tests_passed=10,
            tests_failed=0,
            coverage=1.0,
            mutation_score=1.0,
            mutants_killed=10,
            mutants_total=10,
            probe_results=[],
            sandbox_outcome="OK",
            dep_findings=[],
            static_scanning_done=True,
            mutation_testing_done=True,
            sandbox_executing_done=True,
            dependency_scanning_done=True,
        )

        for dim_key in ["E", "M", "S", "C", "D"]:
            dim = result.dimensions[dim_key]
            assert isinstance(dim, DimensionScore)
            assert 0 <= dim.score <= 100
            assert 0.0 <= dim.coverage <= 1.0
            assert dim.state in DimensionState
            assert isinstance(dim.details, dict)


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
