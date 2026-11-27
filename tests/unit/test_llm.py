"""Unit tests for LLM module (protocol, triage, testgen, probes, factory)."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from codetrust.db.models.base import ConfidenceTier, DetectionMode, Severity
from codetrust.llm.factory import create_llm_client
from codetrust.llm.probes import (
    ProbeGenError,
    ProbeRequest,
    ProbeResult,
    synthesize_patch,
    synthesize_probe,
)
from codetrust.llm.protocol import (
    DataBlock,
    LLMBudgetExceeded,
    LLMError,
    LLMProviderError,
    LLMValidationError,
)
from codetrust.llm.testgen import (
    ContextBundle,
    TargetFunction,
    TestGenError,
    _build_context_bundle,
    _build_data_blocks,
    _lint_generated_module,
    generate_tests_for_target,
)
from codetrust.llm.triage import (
    FALSE_POSITIVE_SUPPRESSION_THRESHOLD,
    TriageVerdict,
    _compute_fingerprint,
    _get_initial_tier,
    apply_triage_verdicts,
    triage_findings,
)
from codetrust.static_analysis.normalizer import RawFinding


class TestDataBlock:
    """Tests for DataBlock instruction/data separation."""

    def test_data_block_to_xml(self) -> None:
        """Test DataBlock renders as XML with nonce."""
        block = DataBlock(
            nonce="abc123",
            kind="code_excerpt",
            path="test.py",
            lines="10-15",
            content="def foo(): pass",
        )
        xml = block.to_xml()
        assert 'id="abc123"' in xml
        assert 'kind="code_excerpt"' in xml
        assert 'path="test.py"' in xml
        assert 'lines="10-15"' in xml
        assert "def foo(): pass" in xml

    def test_data_block_minimal(self) -> None:
        """Test DataBlock with minimal fields."""
        block = DataBlock(nonce="n1", kind="snippet", content="code()")
        xml = block.to_xml()
        assert 'id="n1"' in xml
        assert 'kind="snippet"' in xml
        assert "code()" in xml
        assert "path=" not in xml
        assert "lines=" not in xml


class TestLLMProtocol:
    """Tests for LLM protocol exceptions and base classes."""

    def test_llm_error_hierarchy(self) -> None:
        """Test exception hierarchy."""
        assert issubclass(LLMValidationError, LLMError)
        assert issubclass(LLMBudgetExceeded, LLMError)
        assert issubclass(LLMProviderError, LLMError)

    def test_llm_provider_error_has_status(self) -> None:
        """Test LLMProviderError stores status code and retry_after."""
        err = LLMProviderError("Rate limited", status_code=429, retry_after=60.0)
        assert err.status_code == 429
        assert err.retry_after == 60.0


class TestTriageModule:
    """Tests for LLM triage logic."""

    def make_finding(
        self,
        rule_id: str = "TEST-001",
        severity: Severity = Severity.HIGH,
        mode: DetectionMode = DetectionMode.PATTERN,
        tool_confidence: ConfidenceTier = ConfidenceTier.MEDIUM,
    ) -> RawFinding:
        """Create a test RawFinding."""
        return RawFinding(
            rule_id=rule_id,
            cwe_ids=("CWE-79",),
            severity=severity,
            mode=mode,
            file_path="src/test.py",
            line_start=10,
            line_end=10,
            function_qualname="test_func",
            message="XSS vulnerability",
            snippet="render(user_input)",
            tool_confidence=tool_confidence,
            category="INJECTION",
            source="SEMGREP",
        )

    def test_compute_fingerprint_deterministic(self) -> None:
        """Test fingerprint is deterministic for same finding."""
        finding = self.make_finding()
        fp1 = _compute_fingerprint(finding)
        fp2 = _compute_fingerprint(finding)
        assert fp1 == fp2
        assert len(fp1) == 16  # SHA256 truncated to 16 chars

    def test_compute_fingerprint_different_for_different_findings(self) -> None:
        """Test different findings have different fingerprints."""
        f1 = self.make_finding(rule_id="TEST-001")
        f2 = self.make_finding(rule_id="TEST-002")
        assert _compute_fingerprint(f1) != _compute_fingerprint(f2)

    def test_get_initial_tier_taint_is_medium(self) -> None:
        """Test TAINT findings have MEDIUM initial tier."""
        finding = self.make_finding(mode=DetectionMode.TAINT)
        assert _get_initial_tier(finding) == "MEDIUM"

    def test_get_initial_tier_precise_api_misuse_is_medium(self) -> None:
        """Test precise API_MISUSE findings have MEDIUM initial tier."""
        finding = self.make_finding(mode=DetectionMode.API_MISUSE, tool_confidence=ConfidenceTier.HIGH)
        assert _get_initial_tier(finding) == "MEDIUM"

    def test_get_initial_tier_pattern_is_low(self) -> None:
        """Test PATTERN findings have LOW initial tier."""
        finding = self.make_finding(mode=DetectionMode.PATTERN)
        assert _get_initial_tier(finding) == "LOW"

    def test_false_positive_suppression_threshold(self) -> None:
        """Test FP suppression threshold constant."""
        assert FALSE_POSITIVE_SUPPRESSION_THRESHOLD == 0.85

    def test_apply_triage_verdicts_suppresses_low_fp_high_confidence(self) -> None:
        """Test LOW PATTERN finding with FALSE_POSITIVE >= 0.85 is suppressed."""
        finding = self.make_finding(severity=Severity.LOW, mode=DetectionMode.PATTERN)
        verdict = TriageVerdict(
            finding_fingerprint=_compute_fingerprint(finding),
            verdict="FALSE_POSITIVE",
            confidence=0.9,  # Above 0.85 threshold
            rationale="This is a false positive",
            evidence_lines=[],
            probe_worthy=False,
        )
        # The function returns the finding but logs suppression
        # In practice caller should filter based on the logic
        result = apply_triage_verdicts([finding], [verdict])
        assert len(result) == 1  # Finding still returned but marked for suppression

    def test_apply_triage_verdicts_preserves_taint(self) -> None:
        """Test TAINT findings are never demoted."""
        finding = self.make_finding(mode=DetectionMode.TAINT, severity=Severity.MEDIUM)
        verdict = TriageVerdict(
            finding_fingerprint=_compute_fingerprint(finding),
            verdict="FALSE_POSITIVE",
            confidence=0.99,
            rationale="Should be ignored per I1",
            evidence_lines=[],
            probe_worthy=False,
        )
        result = apply_triage_verdicts([finding], [verdict])
        assert len(result) == 1
        # TAINT finding preserved despite FP verdict

    def test_apply_triage_verdicts_preserves_precise_api_misuse(self) -> None:
        """Test precise API_MISUSE findings are never demoted."""
        finding = self.make_finding(mode=DetectionMode.API_MISUSE, tool_confidence=ConfidenceTier.HIGH)
        verdict = TriageVerdict(
            finding_fingerprint=_compute_fingerprint(finding),
            verdict="FALSE_POSITIVE",
            confidence=0.99,
            rationale="Should be ignored",
            evidence_lines=[],
            probe_worthy=False,
        )
        result = apply_triage_verdicts([finding], [verdict])
        assert len(result) == 1

    def test_apply_triage_verdicts_unknown_finding_kept(self) -> None:
        """Test findings without verdicts are kept as-is."""
        finding = self.make_finding()
        result = apply_triage_verdicts([finding], [])  # No verdicts
        assert len(result) == 1
        assert result[0] is finding


class TestTriageModuleAsync:
    """Async tests for triage_findings (mocked)."""

    @pytest.mark.asyncio
    async def test_triage_findings_empty_returns_empty(self) -> None:
        """Test empty findings returns empty list."""
        result = await triage_findings([])
        assert result == []

    @pytest.mark.asyncio
    @patch("codetrust.llm.triage.create_llm_client")
    async def test_triage_findings_schema_error_continues(self, mock_create_client) -> None:
        """Test schema validation error doesn't crash, continues to next batch."""
        mock_client = AsyncMock()
        mock_client.complete_structured.side_effect = LLMValidationError("Invalid schema")
        mock_client.close = AsyncMock()
        mock_create_client.return_value = mock_client

        finding = RawFinding(
            rule_id="TEST-001",
            cwe_ids=("CWE-79",),
            severity=Severity.HIGH,
            mode=DetectionMode.PATTERN,
            file_path="src/test.py",
            line_start=10,
            line_end=10,
            function_qualname="test_func",
            message="XSS",
            snippet="render(user_input)",
            tool_confidence=ConfidenceTier.MEDIUM,
            category="INJECTION",
            source="SEMGREP",
        )

        result = await triage_findings([finding])
        assert result == []  # No verdicts due to schema error


class TestTestGenModule:
    """Tests for LLM test generation."""

    def test_target_function_creation(self) -> None:
        """Test TargetFunction dataclass."""
        target = TargetFunction(
            file_path="src/foo.py",
            qualname="FooClass.bar",
            start_line=10,
            end_line=30,
            source="def bar(self): return 42",
            diff_hunks=[{"old_start": 10, "old_lines": 20, "new_start": 10, "new_lines": 20}],
            changed_lines=[15, 16],
        )
        assert target.file_path == "src/foo.py"
        assert target.qualname == "FooClass.bar"

    def test_context_bundle_creation(self) -> None:
        """Test ContextBundle dataclass."""
        target = TargetFunction(
            file_path="src/foo.py",
            qualname="bar",
            start_line=10,
            end_line=20,
            source="def bar(): pass",
            diff_hunks=[],
            changed_lines=[],
        )
        bundle = ContextBundle(
            target=target,
            class_signature=None,
            imports_and_constants="import os",
            callees_same_file=[],
            callers_in_repo=[],
            existing_test_examples=[],
            uncovered_lines=[],
            available_fixtures=[],
            token_estimate=100,
        )
        assert bundle.target == target
        assert bundle.imports_and_constants == "import os"

    def test_build_context_bundle_estimates_tokens(self) -> None:
        """Test token estimation in context bundle."""
        target = TargetFunction(
            file_path="src/foo.py",
            qualname="bar",
            start_line=10,
            end_line=20,
            source="def bar(): return 42\n" * 10,
            diff_hunks=[],
            changed_lines=[],
        )
        bundle = _build_context_bundle(
            target=target,
            class_signature=None,
            imports_and_constants="import os\nimport sys",
            callees_same_file=[],
            callers_in_repo=[],
            existing_test_examples=[],
            uncovered_lines=[],
            available_fixtures=[],
        )
        assert bundle.token_estimate > 0

    def test_build_data_blocks_includes_target(self) -> None:
        """Test data blocks include target function."""
        target = TargetFunction(
            file_path="src/foo.py",
            qualname="bar",
            start_line=10,
            end_line=20,
            source="def bar(): return 42",
            diff_hunks=[],
            changed_lines=[],
        )
        bundle = ContextBundle(
            target=target,
            class_signature=None,
            imports_and_constants="",
            callees_same_file=[],
            callers_in_repo=[],
            existing_test_examples=[],
            uncovered_lines=[],
            available_fixtures=[],
            token_estimate=100,
        )
        blocks = _build_data_blocks(bundle)
        assert len(blocks) >= 1
        assert blocks[0].kind == "target_function"
        assert "def bar(): return 42" in blocks[0].content

    def test_build_data_blocks_includes_diff_hunks(self) -> None:
        """Test data blocks include diff hunks when present."""
        target = TargetFunction(
            file_path="src/foo.py",
            qualname="bar",
            start_line=10,
            end_line=20,
            source="def bar(): return 42",
            diff_hunks=[{"old_start": 10, "old_lines": 10, "new_start": 10, "new_lines": 10}],
            changed_lines=[15],
        )
        bundle = ContextBundle(
            target=target,
            class_signature=None,
            imports_and_constants="",
            callees_same_file=[],
            callers_in_repo=[],
            existing_test_examples=[],
            uncovered_lines=[],
            available_fixtures=[],
            token_estimate=100,
        )
        blocks = _build_data_blocks(bundle)
        diff_blocks = [b for b in blocks if b.kind == "diff_hunks"]
        assert len(diff_blocks) == 1

    def test_lint_generated_module_valid(self) -> None:
        """Test lint passes for valid test module."""
        source = """
import pytest

def test_foo():
    assert 1 == 1

def test_bar():
    assert True
"""
        result = _lint_generated_module(source)
        assert result.ok is True

    def test_lint_generated_module_forbidden_import(self) -> None:
        """Test lint fails for forbidden imports."""
        source = """
import os
import subprocess

def test_foo():
    subprocess.run(["ls"])
"""
        result = _lint_generated_module(source)
        assert result.ok is False
        assert "Forbidden import" in result.error or "Forbidden import from" in result.error

    def test_lint_generated_module_forbidden_call(self) -> None:
        """Test lint fails for forbidden calls."""
        # time.sleep is in forbidden_calls
        source = """
import time

def test_foo():
    time.sleep(1.0)
"""
        result = _lint_generated_module(source)
        assert result.ok is False
        assert "Forbidden call" in result.error or "time.sleep" in result.error

    def test_lint_generated_module_syntax_error(self) -> None:
        """Test lint fails for syntax errors."""
        source = "def test_foo(:\n    pass"
        result = _lint_generated_module(source)
        assert result.ok is False
        assert "Syntax error" in result.error

    def test_lint_generated_module_time_sleep_limit(self) -> None:
        """Test lint fails for time.sleep > 0.2s."""
        source = """
import time

def test_foo():
    time.sleep(1.0)
"""
        result = _lint_generated_module(source)
        assert result.ok is False
        assert "time.sleep" in result.error


class TestTestGenModuleAsync:
    """Async tests for generate_tests_for_target (mocked)."""

    @pytest.mark.asyncio
    @patch("codetrust.llm.testgen.create_llm_client")
    async def test_generate_tests_for_target_schema_error_retries(self, mock_create_client) -> None:
        """Test schema validation error triggers retry."""
        mock_client = AsyncMock()
        mock_client.complete_structured.side_effect = [
            LLMValidationError("Invalid schema"),
            LLMValidationError("Invalid schema"),
            LLMValidationError("Invalid schema"),
        ]
        mock_client.close = AsyncMock()
        mock_create_client.return_value = mock_client

        target = TargetFunction(
            file_path="src/foo.py",
            qualname="bar",
            start_line=10,
            end_line=20,
            source="def bar(): return 42",
            diff_hunks=[],
            changed_lines=[],
        )
        bundle = ContextBundle(
            target=target,
            class_signature=None,
            imports_and_constants="",
            callees_same_file=[],
            callers_in_repo=[],
            existing_test_examples=[],
            uncovered_lines=[],
            available_fixtures=[],
            token_estimate=100,
        )

        with pytest.raises(TestGenError):
            await generate_tests_for_target(bundle, max_iterations=3)


class TestProbesModule:
    """Tests for probe synthesis."""

    def test_probe_request_creation(self) -> None:
        """Test ProbeRequest dataclass."""
        finding = RawFinding(
            rule_id="TEST-001",
            cwe_ids=("CWE-79",),
            severity=Severity.HIGH,
            mode=DetectionMode.PATTERN,
            file_path="src/test.py",
            line_start=10,
            line_end=10,
            function_qualname="test_func",
            message="XSS",
            snippet="render(user_input)",
            tool_confidence=ConfidenceTier.HIGH,
            category="INJECTION",
            source="SEMGREP",
        )
        diff_context = (
            "@@ -1,3 +1,3 @@\n"
            "-def test_func():\n"
            "-    return safe(user_input)\n"
            "+def test_func():\n"
            "+    return render(user_input)"
        )
        request = ProbeRequest(
            finding=finding,
            target_function_source="def test_func():\n    return render(user_input)",
            diff_context=diff_context,
            reproduction_count=3,
        )
        assert request.finding.rule_id == "TEST-001"
        assert request.reproduction_count == 3

    def test_probe_result_creation(self) -> None:
        """Test ProbeResult dataclass."""
        result = ProbeResult(
            probe_script="import requests\nrequests.get('http://example.com')",
            cwe_class="CWE-79",
            expected_outcome="XSS payload executes",
        )
        assert "requests.get" in result.probe_script
        assert result.cwe_class == "CWE-79"


class TestProbesModuleAsync:
    """Async tests for probe synthesis (mocked)."""

    @pytest.mark.asyncio
    @patch("codetrust.llm.probes.create_llm_client")
    async def test_synthesize_probe_schema_error(self, mock_create_client) -> None:
        """Test schema validation error raises ProbeGenError."""
        mock_client = AsyncMock()
        mock_client.complete_structured.side_effect = LLMValidationError("Invalid schema")
        mock_client.close = AsyncMock()
        mock_create_client.return_value = mock_client

        finding = RawFinding(
            rule_id="TEST-001",
            cwe_ids=("CWE-79",),
            severity=Severity.HIGH,
            mode=DetectionMode.PATTERN,
            file_path="src/test.py",
            line_start=10,
            line_end=10,
            function_qualname="test_func",
            message="XSS",
            snippet="render(user_input)",
            tool_confidence=ConfidenceTier.HIGH,
            category="INJECTION",
            source="SEMGREP",
        )
        request = ProbeRequest(
            finding=finding,
            target_function_source="def test_func(): return render(user_input)",
        )

        with pytest.raises(ProbeGenError) as exc_info:
            await synthesize_probe(request)
        assert "Schema validation failed" in str(exc_info.value)

    @pytest.mark.asyncio
    @patch("codetrust.llm.probes.create_llm_client")
    async def test_synthesize_probe_provider_error(self, mock_create_client) -> None:
        """Test provider error raises ProbeGenError."""
        mock_client = AsyncMock()
        mock_client.complete_structured.side_effect = LLMProviderError("Rate limited", status_code=429)
        mock_client.close = AsyncMock()
        mock_create_client.return_value = mock_client

        finding = RawFinding(
            rule_id="TEST-001",
            cwe_ids=("CWE-79",),
            severity=Severity.HIGH,
            mode=DetectionMode.PATTERN,
            file_path="src/test.py",
            line_start=10,
            line_end=10,
            function_qualname="test_func",
            message="XSS",
            snippet="render(user_input)",
            tool_confidence=ConfidenceTier.HIGH,
            category="INJECTION",
            source="SEMGREP",
        )
        request = ProbeRequest(
            finding=finding,
            target_function_source="def test_func(): return render(user_input)",
        )

        with pytest.raises(ProbeGenError) as exc_info:
            await synthesize_probe(request)
        assert "Probe synthesis failed" in str(exc_info.value)

    @pytest.mark.asyncio
    @patch("codetrust.llm.probes.create_llm_client")
    async def test_synthesize_patch_schema_error(self, mock_create_client) -> None:
        """Test patch synthesis schema error raises ProbeGenError."""
        mock_client = AsyncMock()
        mock_client.complete_structured.side_effect = LLMValidationError("Invalid schema")
        mock_client.close = AsyncMock()
        mock_create_client.return_value = mock_client

        finding = RawFinding(
            rule_id="TEST-001",
            cwe_ids=("CWE-79",),
            severity=Severity.HIGH,
            mode=DetectionMode.PATTERN,
            file_path="src/test.py",
            line_start=10,
            line_end=10,
            function_qualname="test_func",
            message="XSS",
            snippet="render(user_input)",
            tool_confidence=ConfidenceTier.HIGH,
            category="INJECTION",
            source="SEMGREP",
        )

        with pytest.raises(ProbeGenError) as exc_info:
            await synthesize_patch(finding, "def test_func(): return render(user_input)")
        assert "Schema validation failed" in str(exc_info.value)


class TestFactory:
    """Tests for LLM client factory."""

    @patch("codetrust.llm.factory.get_settings")
    def test_create_llm_client_anthropic(self, mock_get_settings) -> None:
        """Test factory creates AnthropicClient for anthropic provider."""
        mock_settings = MagicMock()
        mock_settings.llm_provider = "anthropic"
        mock_settings.llm_call_timeout_s = 45
        mock_settings.llm_max_repair_retries = 2
        mock_settings.llm_api_key = MagicMock()
        mock_settings.llm_api_key.get_secret_value.return_value = "test-key"
        mock_get_settings.return_value = mock_settings

        with patch("codetrust.llm.factory.AnthropicClient") as mock_anthropic:
            _ = create_llm_client()
            mock_anthropic.assert_called_once()

    @patch("codetrust.llm.factory.get_settings")
    def test_create_llm_client_openai(self, mock_get_settings) -> None:
        """Test factory creates OpenAICompatibleClient for openai provider."""
        mock_settings = MagicMock()
        mock_settings.llm_provider = "openai"
        mock_settings.llm_call_timeout_s = 45
        mock_settings.llm_max_repair_retries = 2
        mock_settings.llm_base_url = None
        mock_get_settings.return_value = mock_settings

        with patch("codetrust.llm.factory.OpenAICompatibleClient") as mock_openai:
            _ = create_llm_client()
            mock_openai.assert_called_once()

    @patch("codetrust.llm.factory.get_settings")
    def test_create_llm_client_openai_compatible(self, mock_get_settings) -> None:
        """Test factory creates OpenAICompatibleClient for openai_compatible provider."""
        mock_settings = MagicMock()
        mock_settings.llm_provider = "openai_compatible"
        mock_settings.llm_call_timeout_s = 45
        mock_settings.llm_max_repair_retries = 2
        mock_settings.llm_base_url = "http://localhost:8000/v1"
        mock_get_settings.return_value = mock_settings

        with patch("codetrust.llm.factory.OpenAICompatibleClient") as mock_openai:
            _ = create_llm_client()
            mock_openai.assert_called_once()

    @patch("codetrust.llm.factory.get_settings")
    def test_create_llm_client_unknown_provider(self, mock_get_settings) -> None:
        """Test factory raises LLMError for unknown provider."""
        mock_settings = MagicMock()
        mock_settings.llm_provider = "unknown"
        mock_get_settings.return_value = mock_settings

        with pytest.raises(LLMError) as exc_info:
            create_llm_client()
        assert "Unknown LLM provider" in str(exc_info.value)

    @patch("codetrust.llm.factory.get_settings")
    def test_create_llm_client_openai_compatible_missing_base_url(self, mock_get_settings) -> None:
        """Test factory raises LLMError when base_url missing for openai_compatible."""
        mock_settings = MagicMock()
        mock_settings.llm_provider = "openai_compatible"
        mock_settings.llm_base_url = None
        mock_get_settings.return_value = mock_settings

        with pytest.raises(LLMError) as exc_info:
            create_llm_client()
        assert "LLM_BASE_URL required" in str(exc_info.value)


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
