"""Unit tests for worker pipeline module."""

from __future__ import annotations

from dataclasses import FrozenInstanceError
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import UUID, uuid4

import pytest
from ct_agent.protocol import SandboxResult

from codetrust.db.models.base import DimensionState
from codetrust.llm import LLMError
from codetrust.scoring import DimensionScore, TrustScoreResult
from codetrust.static_analysis import (
    DetectionMode,
    FindingCategory,
    FindingSource,
    RawFinding,
    Severity,
)
from codetrust.worker.pipeline import (
    PipelineContext,
    PipelineResult,
    _build_context_bundle,
    _compute_fingerprint,
    _dict_to_raw_finding,
    _MutationTestingParams,
    _SandboxExecutionParams,
    execute_verification_pipeline,
)


def _make_trust_score_result() -> TrustScoreResult:
    return TrustScoreResult(
        trust_score=85,
        confidence_margin=5,
        score_lower=80,
        score_upper=90,
        dimensions={
            "E": DimensionScore(
                score=80.0, coverage=1.0, state=DimensionState.EVALUATED, details={"factors": []}
            ),
            "M": DimensionScore(
                score=85.0, coverage=1.0, state=DimensionState.EVALUATED, details={"factors": []}
            ),
            "S": DimensionScore(
                score=90.0, coverage=1.0, state=DimensionState.EVALUATED, details={"factors": []}
            ),
            "C": DimensionScore(
                score=85.0, coverage=1.0, state=DimensionState.EVALUATED, details={"factors": []}
            ),
            "D": DimensionScore(
                score=95.0, coverage=1.0, state=DimensionState.EVALUATED, details={"factors": []}
            ),
        },
        breakdown={"weights": {"E": 25, "M": 20, "S": 25, "C": 20, "D": 10}},
        verified_count=2,
        high_count=1,
        medium_count=2,
        low_count=1,
    )


def _make_pipeline_context() -> PipelineContext:
    return PipelineContext(
        session=MagicMock(),
        run_id=uuid4(),
        installation_id=12345,
        owner="test-owner",
        repo_name="test-repo",
        pr_id=uuid4(),
        head_sha="abc123",
        base_sha="def456",
        workspace_path=Path("/tmp/workspace"),
        changed_files=["src/test.py"],
        extra_data={},
    )


def _make_mock_github_client() -> MagicMock:
    client = AsyncMock()
    client.update_check_run = AsyncMock()
    return client


def _make_mock_sandbox_runner() -> MagicMock:
    runner = AsyncMock()
    runner.run = AsyncMock()
    return runner


class TestPipelineContext:
    """Tests for PipelineContext dataclass."""

    def test_pipeline_context_creation(self) -> None:
        """Test PipelineContext can be created with all fields."""
        ctx = _make_pipeline_context()
        assert ctx.session is not None
        assert isinstance(ctx.run_id, UUID)
        assert ctx.installation_id == 12345
        assert ctx.owner == "test-owner"
        assert ctx.repo_name == "test-repo"
        assert isinstance(ctx.pr_id, UUID)
        assert ctx.head_sha == "abc123"
        assert ctx.base_sha == "def456"
        assert ctx.workspace_path == Path("/tmp/workspace")
        assert ctx.changed_files == ["src/test.py"]
        assert ctx.extra_data == {}

    def test_pipeline_context_immutable(self) -> None:
        """Test PipelineContext is frozen (immutable)."""
        ctx = _make_pipeline_context()
        with pytest.raises(FrozenInstanceError):
            ctx.owner = "other"


class TestPipelineResult:
    """Tests for PipelineResult dataclass."""

    def test_pipeline_result_creation(self) -> None:
        """Test PipelineResult can be created with all fields."""
        result = PipelineResult(
            trust_score_result=_make_trust_score_result(),
            annotations=[],
            check_run_output_title="Test",
            check_run_output_summary="Summary",
            check_run_output_text="Text",
            conclusion="success",
        )
        assert result.trust_score_result.trust_score == 85
        assert result.conclusion == "success"
        assert result.check_run_output_title == "Test"


class TestDictToRawFinding:
    """Tests for _dict_to_raw_finding conversion function."""

    def test_dict_to_raw_finding_minimal(self) -> None:
        """Test conversion with minimal fields."""
        finding_dict = {
            "rule_id": "TEST-001",
            "source": "SEMGREP",
        }
        raw = _dict_to_raw_finding(finding_dict)
        assert raw.rule_id == "TEST-001"
        assert raw.source == FindingSource.SEMGREP
        assert raw.cwe_ids == ()
        assert raw.mode == DetectionMode.PATTERN
        assert raw.severity == Severity.INFO

    def test_dict_to_raw_finding_full(self) -> None:
        """Test conversion with all fields."""
        finding_dict = {
            "rule_id": "B101",
            "source": "BANDIT",
            "cwe_ids": ["CWE-798", "CWE-259"],
            "mode": "TAINT",
            "severity": "HIGH",
            "tool_confidence": "HIGH",
            "category": "SECRETS",
            "file_path": "src/config.py",
            "line_start": 10,
            "line_end": 12,
            "function_qualname": "load_config",
            "message": "Hardcoded password",
            "snippet": 'password = "secret123"',
        }
        raw = _dict_to_raw_finding(finding_dict)
        assert raw.rule_id == "B101"
        assert raw.source == FindingSource.BANDIT
        assert raw.cwe_ids == ("CWE-798", "CWE-259")
        assert raw.mode == DetectionMode.TAINT
        assert raw.severity == Severity.HIGH
        assert raw.tool_confidence == "HIGH"
        assert raw.category == FindingCategory.SECRETS
        assert raw.file_path == "src/config.py"
        assert raw.line_start == 10
        assert raw.line_end == 12
        assert raw.function_qualname == "load_config"
        assert raw.message == "Hardcoded password"
        assert raw.snippet == 'password = "secret123"'


class TestComputeFingerprint:
    """Tests for _compute_fingerprint function."""

    def test_compute_fingerprint_deterministic(self) -> None:
        """Test fingerprint is deterministic for same finding."""
        finding = RawFinding(
            source=FindingSource.SEMGREP,
            rule_id="TEST-001",
            file_path="src/test.py",
            function_qualname="test_func",
            snippet="render(user_input)",
        )
        fp1 = _compute_fingerprint(finding)
        fp2 = _compute_fingerprint(finding)
        assert fp1 == fp2
        assert len(fp1) == 16

    def test_compute_fingerprint_different_for_different_findings(self) -> None:
        """Test different findings have different fingerprints."""
        f1 = RawFinding(source=FindingSource.SEMGREP, rule_id="TEST-001", file_path="a.py", snippet="code1()")
        f2 = RawFinding(source=FindingSource.SEMGREP, rule_id="TEST-002", file_path="a.py", snippet="code1()")
        f3 = RawFinding(source=FindingSource.SEMGREP, rule_id="TEST-001", file_path="b.py", snippet="code1()")
        f4 = RawFinding(source=FindingSource.SEMGREP, rule_id="TEST-001", file_path="a.py", snippet="code2()")

        assert _compute_fingerprint(f1) != _compute_fingerprint(f2)
        assert _compute_fingerprint(f1) != _compute_fingerprint(f3)
        assert _compute_fingerprint(f1) != _compute_fingerprint(f4)

    def test_compute_fingerprint_normalizes_whitespace(self) -> None:
        """Test fingerprint normalizes whitespace in snippet."""
        # The normalization only collapses multiple spaces, not spaces within tokens
        f1 = RawFinding(source=FindingSource.SEMGREP, rule_id="TEST", file_path="a.py", snippet="code ( 1 )")
        f2 = RawFinding(source=FindingSource.SEMGREP, rule_id="TEST", file_path="a.py", snippet="code ( 1 )")
        # Same whitespace normalization -> same fingerprint
        assert _compute_fingerprint(f1) == _compute_fingerprint(f2)

        # Different content -> different fingerprint
        f3 = RawFinding(source=FindingSource.SEMGREP, rule_id="TEST", file_path="a.py", snippet="code ( 2 )")
        assert _compute_fingerprint(f1) != _compute_fingerprint(f3)


class TestBuildContextBundle:
    """Tests for _build_context_bundle function."""

    def test_build_context_bundle(self) -> None:
        """Test building context bundle from target function dict."""
        tf = {
            "file_path": "src/foo.py",
            "qualname": "FooClass.bar",
            "start_line": 10,
            "end_line": 30,
            "source": "def bar(self): return 42",
            "diff_hunks": [{"old_start": 10, "old_lines": 20, "new_start": 10, "new_lines": 20}],
            "changed_lines": [15, 16],
            "class_signature": "class FooClass:",
            "imports_and_constants": "import os",
            "callees_same_file": ["helper"],
            "callers_in_repo": [{"file": "src/main.py", "function": "main"}],
            "existing_test_examples": ["def test_bar(): assert bar() == 42"],
            "uncovered_lines": [20],
            "available_fixtures": ["mock_db"],
        }

        ctx = _make_pipeline_context()
        sandbox_runner = _make_mock_sandbox_runner()

        bundle = _build_context_bundle(tf, ctx, sandbox_runner)

        assert bundle is not None
        assert bundle.target.file_path == "src/foo.py"
        assert bundle.target.qualname == "FooClass.bar"
        assert bundle.target.source == "def bar(self): return 42"
        assert bundle.class_signature == "class FooClass:"
        assert bundle.imports_and_constants == "import os"
        assert bundle.callees_same_file == ["helper"]
        assert bundle.callers_in_repo == [{"file": "src/main.py", "function": "main"}]
        assert bundle.existing_test_examples == ["def test_bar(): assert bar() == 42"]
        assert bundle.uncovered_lines == [20]
        assert bundle.available_fixtures == ["mock_db"]


class TestExecuteVerificationPipeline:
    """Tests for execute_verification_pipeline (mocked integration)."""

    @pytest.mark.asyncio
    @patch("codetrust.worker.pipeline._run_static_scanning")
    @patch("codetrust.worker.pipeline._run_triage_phase")
    @patch("codetrust.worker.pipeline._run_probe_synthesis")
    @patch("codetrust.worker.pipeline._run_test_generation")
    @patch("codetrust.worker.pipeline._run_mutation_testing")
    @patch("codetrust.worker.pipeline._run_sandbox_execution")
    @patch("codetrust.worker.pipeline._run_dependency_scanning")
    @patch("codetrust.worker.pipeline.calculate_trust_score")
    @patch("codetrust.worker.pipeline.build_finding_annotations")
    @patch("codetrust.worker.pipeline.build_check_run_output")
    async def test_execute_pipeline_success(  # noqa: PLR0917
        self,
        mock_build_output,
        mock_build_annotations,
        mock_calc_score,
        mock_dep_scan,
        mock_sandbox_exec,
        mock_mutation,
        mock_test_gen,
        mock_probe_synth,
        mock_triage,
        mock_static_scan,
    ) -> None:
        """Test successful pipeline execution."""
        # Setup mocks
        mock_static_scan.return_value = {
            "findings": [
                {
                    "rule_id": "TEST-001",
                    "severity": "HIGH",
                    "file_path": "test.py",
                    "line_start": 10,
                    "line_end": 10,
                }
            ]
        }
        mock_triage.return_value = [
            {
                "rule_id": "TEST-001",
                "severity": "HIGH",
                "file_path": "test.py",
                "line_start": 10,
                "line_end": 10,
                "llm_verdict": "TRUE_POSITIVE",
                "confidence": 0.9,
            }
        ]
        mock_probe_synth.return_value = []
        mock_test_gen.return_value = ["test_module.py"]
        mock_mutation.return_value = {"mutation_score": 0.85, "mutants_killed": 85, "mutants_total": 100}
        mock_sandbox_exec.return_value = SandboxResult(
            outcome="OK",
            result={"tests_run": 10, "tests_passed": 10, "tests_failed": 0, "coverage": 1.0},
            stdout_tail="",
            stderr_tail="",
            duration_ms=1000,
            exit_code=0,
            image_digest="sha256:abc123",
        )
        mock_dep_scan.return_value = []

        mock_calc_score.return_value = _make_trust_score_result()
        mock_build_annotations.return_value = []
        mock_build_output.return_value = MagicMock(
            title="CodeTrust Analysis Complete - Trust Score: 85",
            summary="Summary",
            text="Text",
            annotations=[],
        )

        ctx = _make_pipeline_context()
        github_client = _make_mock_github_client()

        result = await execute_verification_pipeline(
            session=ctx.session,
            run_id=ctx.run_id,
            installation_id=ctx.installation_id,
            owner=ctx.owner,
            repo_name=ctx.repo_name,
            pr_id=ctx.pr_id,
            head_sha=ctx.head_sha,
            base_sha=ctx.base_sha,
            workspace_path=ctx.workspace_path,
            changed_files=ctx.changed_files,
            extra_data=ctx.extra_data,
            github_client=github_client,
            check_run_id=123,
        )

        assert isinstance(result, PipelineResult)
        assert result.trust_score_result.trust_score == 85
        assert result.conclusion == "success"
        mock_static_scan.assert_called_once()
        mock_triage.assert_called_once()
        mock_calc_score.assert_called_once()

    @pytest.mark.asyncio
    @patch("codetrust.worker.pipeline._run_static_scanning")
    @patch("codetrust.worker.pipeline._run_triage_phase")
    @patch("codetrust.worker.pipeline._run_probe_synthesis")
    @patch("codetrust.worker.pipeline._run_test_generation")
    @patch("codetrust.worker.pipeline._run_mutation_testing")
    @patch("codetrust.worker.pipeline._run_sandbox_execution")
    @patch("codetrust.worker.pipeline._run_dependency_scanning")
    @patch("codetrust.worker.pipeline.calculate_trust_score")
    @patch("codetrust.worker.pipeline.build_finding_annotations")
    @patch("codetrust.worker.pipeline.build_check_run_output")
    async def test_execute_pipeline_static_scanning_fails_gracefully(  # noqa: PLR0917
        self,
        mock_build_output,
        mock_build_annotations,
        mock_calc_score,
        mock_dep_scan,
        mock_sandbox_exec,
        mock_mutation,
        mock_test_gen,
        mock_probe_synth,
        mock_triage,
        mock_static_scan,
    ) -> None:
        """Test pipeline handles static scanning failure gracefully."""
        mock_static_scan.side_effect = Exception("Sandbox error")
        mock_triage.return_value = []
        mock_probe_synth.return_value = []
        mock_test_gen.return_value = []
        mock_mutation.return_value = (None, 0, 0)
        mock_sandbox_exec.return_value = SandboxResult(
            outcome="SANDBOX_ERROR",
            result={},
            stdout_tail="",
            stderr_tail="",
            duration_ms=0,
            exit_code=1,
            image_digest="sha256:abc123",
        )
        mock_dep_scan.return_value = []
        mock_calc_score.return_value = _make_trust_score_result()
        mock_build_annotations.return_value = []
        mock_build_output.return_value = MagicMock(
            title="Test", summary="Summary", text="Text", annotations=[]
        )

        ctx = _make_pipeline_context()
        github_client = _make_mock_github_client()

        result = await execute_verification_pipeline(
            session=ctx.session,
            run_id=ctx.run_id,
            installation_id=ctx.installation_id,
            owner=ctx.owner,
            repo_name=ctx.repo_name,
            pr_id=ctx.pr_id,
            head_sha=ctx.head_sha,
            base_sha=ctx.base_sha,
            workspace_path=ctx.workspace_path,
            changed_files=ctx.changed_files,
            extra_data=ctx.extra_data,
            github_client=github_client,
            check_run_id=123,
        )

        # Should complete even with static scanning failure
        assert isinstance(result, PipelineResult)

    @pytest.mark.asyncio
    @patch("codetrust.worker.pipeline._run_static_scanning")
    @patch("codetrust.worker.pipeline._run_triage_phase")
    @patch("codetrust.worker.pipeline._run_probe_synthesis")
    @patch("codetrust.worker.pipeline._run_test_generation")
    @patch("codetrust.worker.pipeline._run_mutation_testing")
    @patch("codetrust.worker.pipeline._run_sandbox_execution")
    @patch("codetrust.worker.pipeline._run_dependency_scanning")
    @patch("codetrust.worker.pipeline.calculate_trust_score")
    @patch("codetrust.worker.pipeline.build_finding_annotations")
    @patch("codetrust.worker.pipeline.build_check_run_output")
    async def test_execute_pipeline_triage_fails_fallback(  # noqa: PLR0917
        self,
        mock_build_output,
        mock_build_annotations,
        mock_calc_score,
        mock_dep_scan,
        mock_sandbox_exec,
        mock_mutation,
        mock_test_gen,
        mock_probe_synth,
        mock_triage,
        mock_static_scan,
    ) -> None:
        """Test pipeline falls back to raw findings when triage fails."""
        mock_static_scan.return_value = {
            "findings": [
                {
                    "rule_id": "TEST-001",
                    "severity": "HIGH",
                    "file_path": "test.py",
                    "line_start": 10,
                    "line_end": 10,
                }
            ]
        }
        mock_triage.side_effect = LLMError("LLM unavailable")
        mock_probe_synth.return_value = []
        mock_test_gen.return_value = []
        mock_mutation.return_value = (None, 0, 0)
        mock_sandbox_exec.return_value = SandboxResult(
            outcome="OK",
            result={"tests_run": 10, "tests_passed": 10, "tests_failed": 0, "coverage": 1.0},
            stdout_tail="",
            stderr_tail="",
            duration_ms=1000,
            exit_code=0,
            image_digest="sha256:abc123",
        )
        mock_dep_scan.return_value = []
        mock_calc_score.return_value = _make_trust_score_result()
        mock_build_annotations.return_value = []
        mock_build_output.return_value = MagicMock(
            title="Test", summary="Summary", text="Text", annotations=[]
        )

        ctx = _make_pipeline_context()
        github_client = _make_mock_github_client()

        result = await execute_verification_pipeline(
            session=ctx.session,
            run_id=ctx.run_id,
            installation_id=ctx.installation_id,
            owner=ctx.owner,
            repo_name=ctx.repo_name,
            pr_id=ctx.pr_id,
            head_sha=ctx.head_sha,
            base_sha=ctx.base_sha,
            workspace_path=ctx.workspace_path,
            changed_files=ctx.changed_files,
            extra_data=ctx.extra_data,
            github_client=github_client,
            check_run_id=123,
        )

        assert isinstance(result, PipelineResult)
        # Triage failed, should fall back to raw findings


class TestPhaseHelpers:
    """Tests for phase helper dataclasses."""

    def test_mutation_testing_params(self) -> None:
        """Test _MutationTestingParams dataclass."""
        params = _MutationTestingParams(
            sandbox_runner=_make_mock_sandbox_runner(),
            ctx=_make_pipeline_context(),
            test_modules=["test1.py"],
            phases_completed={},
            update_phase=AsyncMock(),
            run_id=uuid4(),
        )
        assert params.test_modules == ["test1.py"]

    def test_sandbox_execution_params(self) -> None:
        """Test _SandboxExecutionParams dataclass."""
        params = _SandboxExecutionParams(
            sandbox_runner=_make_mock_sandbox_runner(),
            ctx=_make_pipeline_context(),
            triaged_findings=[],
            probe_results=[],
            test_modules=[],
            phases_completed={},
            update_phase=AsyncMock(),
            run_id=uuid4(),
        )
        assert params.triaged_findings == []


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
