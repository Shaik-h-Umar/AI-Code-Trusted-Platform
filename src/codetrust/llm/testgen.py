"""LLM-based test generation for dynamic verification.

Implements the iterative test synthesis loop per §4.4.1 of the architecture.
"""

from __future__ import annotations

import ast
import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import structlog
from pydantic import BaseModel, Field

from codetrust.llm.factory import create_llm_client
from codetrust.llm.protocol import DataBlock, LLMCallResult, LLMError, LLMValidationError

logger = structlog.get_logger(__name__)

MAX_SLEEP_SECONDS = 0.2


class GeneratedTestModel(BaseModel):
    name: str = Field(pattern=r"^test_[a-z0-9_]{3,80}$")
    kind: str = Field(pattern="^(REGRESSION|PROPERTY|BOUNDARY|NEGATIVE)$")
    targets_lines: list[int]
    oracle_basis: str = Field(
        pattern="^(DOCSTRING|TYPE_HINTS|EXISTING_TEST|NAMING|DIFF_INTENT|OBSERVED_BEHAVIOR)$"
    )


class GeneratedTestSetModel(BaseModel):
    module_source: str = Field(max_length=12000)
    tests: list[GeneratedTestModel] = Field(min_length=1, max_length=8)
    assumptions: list[str] = Field(max_length=5)


@dataclass(frozen=True, slots=True)
class TargetFunction:
    """Target function for test generation."""

    file_path: str
    qualname: str
    start_line: int
    end_line: int
    source: str
    diff_hunks: list[dict[str, Any]]  # Added/removed lines in this function
    changed_lines: list[int]  # Line numbers on HEAD side


@dataclass(frozen=True, slots=True)
class ContextBundle:
    """Context bundle for test generation."""

    target: TargetFunction
    class_signature: str | None
    imports_and_constants: str
    callees_same_file: list[str]
    callers_in_repo: list[dict[str, Any]]
    existing_test_examples: list[str]
    uncovered_lines: list[int]
    available_fixtures: list[str]
    token_estimate: int


@dataclass(frozen=True, slots=True)
class GeneratedTest:
    """A single generated test."""

    name: str
    kind: str  # REGRESSION | PROPERTY | BOUNDARY | NEGATIVE
    targets_lines: list[int]
    oracle_basis: str


@dataclass(frozen=True, slots=True)
class GeneratedTestSet:
    """Complete generated test module."""

    module_source: str
    tests: list[GeneratedTest]
    assumptions: list[str]


class TestGenError(Exception):
    """Raised when test generation fails."""

    pass


def _load_prompt(prompt_name: str) -> str:
    """Load a prompt template from the prompts directory."""
    prompt_path = Path(__file__).parent / "prompts" / f"{prompt_name}.md"
    if prompt_path.exists():
        return prompt_path.read_text()
    raise TestGenError(f"Prompt template not found: {prompt_name}")


def _build_context_bundle(
    target: TargetFunction,
    *,
    class_signature: str | None,
    imports_and_constants: str,
    callees_same_file: list[str],
    callers_in_repo: list[dict[str, Any]],
    existing_test_examples: list[str],
    uncovered_lines: list[int],
    available_fixtures: list[str],
) -> ContextBundle:
    """Build a ContextBundle from the provided data."""
    # Estimate tokens (rough: 4 chars = 1 token)
    total_chars = len(target.source) + len(imports_and_constants)
    for callee in callees_same_file:
        total_chars += len(callee)
    for caller in callers_in_repo:
        total_chars += len(str(caller))
    for example in existing_test_examples:
        total_chars += len(example)

    return ContextBundle(
        target=target,
        class_signature=class_signature,
        imports_and_constants=imports_and_constants,
        callees_same_file=callees_same_file,
        callers_in_repo=callers_in_repo,
        existing_test_examples=existing_test_examples,
        uncovered_lines=uncovered_lines,
        available_fixtures=available_fixtures,
        token_estimate=total_chars // 4,
    )


def _build_data_blocks(bundle: ContextBundle, feedback: str | None = None) -> list[DataBlock]:
    """Build data blocks for the LLM call."""
    blocks: list[DataBlock] = []

    # Target function
    target_nonce = hashlib.sha256(bundle.target.source.encode()).hexdigest()[:8]
    blocks.append(
        DataBlock(
            nonce=target_nonce,
            kind="target_function",
            path=bundle.target.file_path,
            lines=f"{bundle.target.start_line}-{bundle.target.end_line}",
            content=bundle.target.source,
        )
    )

    # Diff hunks
    if bundle.target.diff_hunks:
        diff_nonce = hashlib.sha256(str(bundle.target.diff_hunks).encode()).hexdigest()[:8]
        blocks.append(
            DataBlock(
                nonce=diff_nonce,
                kind="diff_hunks",
                path=bundle.target.file_path,
                content=json.dumps(bundle.target.diff_hunks, indent=2),
            )
        )

    # Class signature
    if bundle.class_signature:
        blocks.append(
            DataBlock(
                nonce=hashlib.sha256(bundle.class_signature.encode()).hexdigest()[:8],
                kind="class_signature",
                path=bundle.target.file_path,
                content=bundle.class_signature,
            )
        )

    # Imports and constants
    if bundle.imports_and_constants:
        blocks.append(
            DataBlock(
                nonce=hashlib.sha256(bundle.imports_and_constants.encode()).hexdigest()[:8],
                kind="imports_and_constants",
                path=bundle.target.file_path,
                content=bundle.imports_and_constants,
            )
        )

    # Callees
    if bundle.callees_same_file:
        blocks.append(
            DataBlock(
                nonce=hashlib.sha256(str(bundle.callees_same_file).encode()).hexdigest()[:8],
                kind="callees_same_file",
                content=json.dumps(bundle.callees_same_file, indent=2),
            )
        )

    # Callers
    if bundle.callers_in_repo:
        blocks.append(
            DataBlock(
                nonce=hashlib.sha256(str(bundle.callers_in_repo).encode()).hexdigest()[:8],
                kind="callers_in_repo",
                content=json.dumps(bundle.callers_in_repo, indent=2),
            )
        )

    # Existing test examples
    if bundle.existing_test_examples:
        blocks.append(
            DataBlock(
                nonce=hashlib.sha256(str(bundle.existing_test_examples).encode()).hexdigest()[:8],
                kind="existing_test_examples",
                content=json.dumps(bundle.existing_test_examples, indent=2),
            )
        )

    # Uncovered lines (feedback from previous iteration)
    if bundle.uncovered_lines:
        blocks.append(
            DataBlock(
                nonce=hashlib.sha256(str(bundle.uncovered_lines).encode()).hexdigest()[:8],
                kind="uncovered_lines",
                content=json.dumps(bundle.uncovered_lines, indent=2),
            )
        )

    # Available fixtures
    if bundle.available_fixtures:
        blocks.append(
            DataBlock(
                nonce=hashlib.sha256(str(bundle.available_fixtures).encode()).hexdigest()[:8],
                kind="available_fixtures",
                content=json.dumps(bundle.available_fixtures, indent=2),
            )
        )

    # Feedback from previous iteration
    if feedback:
        blocks.append(
            DataBlock(
                nonce="feedback",
                kind="feedback",
                content=feedback,
            )
        )

    return blocks


async def generate_tests_for_target(
    bundle: ContextBundle,
    budget_tokens: int = 8000,
    max_iterations: int = 3,
    coverage_threshold: float = 0.7,
) -> GeneratedTestSet:
    """Generate tests for a target function using iterative synthesis.

    Per §4.4.1: Loop with up to 3 iterations, coverage feedback.
    """
    client = create_llm_client()
    system_prompt = _load_prompt("generate_tests.v1")

    best_result: GeneratedTestSet | None = None
    feedback: str | None = None

    for iteration in range(1, max_iterations + 1):
        data_blocks = _build_data_blocks(bundle, feedback)

        try:
            result: LLMCallResult[GeneratedTestSetModel] = await client.complete_structured(
                schema=GeneratedTestSetModel,
                system_prompt=system_prompt,
                data_blocks=data_blocks,
                model_tier="generate",
                budget_tokens=budget_tokens,
            )

            # Convert to domain objects
            generated = GeneratedTestSet(
                module_source=result.parsed.module_source,
                tests=[
                    GeneratedTest(
                        name=t.name,
                        kind=t.kind,
                        targets_lines=t.targets_lines,
                        oracle_basis=t.oracle_basis,
                    )
                    for t in result.parsed.tests
                ],
                assumptions=result.parsed.assumptions,
            )

            # Lint the generated module (AST validation)
            lint_result = _lint_generated_module(generated.module_source)
            if not lint_result.ok:
                feedback = f"Lint failed: {lint_result.error}"
                logger.warning("testgen_lint_failed", iteration=iteration, error=lint_result.error)
                continue

            # In a real implementation, we'd run the tests in sandbox here
            # and get coverage feedback. For now, we return the first valid result.
            # The sandbox execution and coverage feedback is handled by the worker phase.

            best_result = generated
            break

        except LLMValidationError as e:
            feedback = f"Schema validation failed: {e}"
            logger.warning("testgen_schema_invalid", iteration=iteration, error=str(e))
        except LLMError as e:
            logger.error("testgen_failed", iteration=iteration, error=str(e))
            if iteration == max_iterations:
                raise TestGenError(f"Test generation failed after {max_iterations} iterations") from e

    await client.close()

    if not best_result:
        raise TestGenError("No valid test generation result")

    return best_result


@dataclass(frozen=True, slots=True)
class LintResult:
    """Result of linting a generated test module."""

    ok: bool
    error: str | None = None


def _lint_generated_module(source: str) -> LintResult:
    """Lint a generated test module for safety and correctness."""
    try:
        tree = ast.parse(source)
    except SyntaxError as e:
        return LintResult(ok=False, error=f"Syntax error: {e}")

    # Check for forbidden imports/calls
    forbidden_imports = {
        "socket",
        "subprocess",
        "os.system",
        "os.popen",
        "os.exec",
        "os.fork",
        "ctypes",
        "multiprocessing",
        "threading",
        "eval",
        "exec",
        "compile",
        "__import__",
        "requests",
        "httpx",
        "urllib",
        "aiohttp",
        "sys.exit",
        "signal",
        "resource",
    }

    forbidden_calls = {
        "open",  # absolute paths checked separately
        "time.sleep",
    }

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.split(".")[0] in forbidden_imports:
                    return LintResult(ok=False, error=f"Forbidden import: {alias.name}")
        elif isinstance(node, ast.ImportFrom):
            if node.module and node.module.split(".")[0] in forbidden_imports:
                return LintResult(ok=False, error=f"Forbidden import from: {node.module}")
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id in forbidden_calls:
                return LintResult(ok=False, error=f"Forbidden call: {node.func.id}")
            if (
                isinstance(node.func, ast.Attribute)
                and node.func.attr == "sleep"
                and node.args
                and isinstance(node.args[0], ast.Constant)
                and isinstance(node.args[0].value, (int, float))
                and node.args[0].value > MAX_SLEEP_SECONDS
            ):
                return LintResult(ok=False, error=f"time.sleep > {MAX_SLEEP_SECONDS} not allowed")

    return LintResult(ok=True)
