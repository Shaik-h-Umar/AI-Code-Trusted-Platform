"""CLI entry point for ct-agent."""

import argparse
import contextlib
import json
import os
import sys
import time
from pathlib import Path

from ct_agent.hardening import harden_process
from ct_agent.proc import run_child_process
from ct_agent.protocol import SandboxRequest, SandboxResult


def main() -> int:
    parser = argparse.ArgumentParser(description="ct-agent - CodeTrust in-sandbox agent")
    parser.add_argument("op", choices=["triage", "scan", "prepare", "run-tests", "mutate", "patch-check"])
    args = parser.parse_args()

    # Harden the process
    harden_process()

    # Read request from stdin
    try:
        request_data = json.load(sys.stdin)
        request = SandboxRequest(**request_data)
    except Exception as e:
        result = SandboxResult(
            outcome="PROTOCOL_ERROR",
            exit_code=1,
            duration_ms=0,
            result=None,
            stdout_tail="",
            stderr_tail=f"Failed to parse request: {e}",
            image_digest=os.getenv("SANDBOX_IMAGE_DIGEST", "unknown"),
        )
        print(f"@@CT:{os.getenv('CT_NONCE', 'unknown')}@@{result.model_dump_json()}")
        return 1

    start_time = time.perf_counter()

    try:
        # Dispatch to operation handler
        handler_map = {
            "triage": handle_triage,
            "scan": handle_scan,
            "prepare": handle_prepare,
            "run-tests": handle_run_tests,
            "mutate": handle_mutate,
            "patch-check": handle_patch_check,
        }

        handler = handler_map[args.op]
        result_data = handler(request)

        duration_ms = int((time.perf_counter() - start_time) * 1000)

        result = SandboxResult(
            outcome="OK",
            exit_code=0,
            duration_ms=duration_ms,
            result=result_data,
            stdout_tail="",
            stderr_tail="",
            image_digest=os.getenv("SANDBOX_IMAGE_DIGEST", "unknown"),
        )

    except Exception as e:
        duration_ms = int((time.perf_counter() - start_time) * 1000)
        result = SandboxResult(
            outcome="SANDBOX_ERROR",
            exit_code=1,
            duration_ms=duration_ms,
            result={"error": str(e)},
            stdout_tail="",
            stderr_tail=str(e),
            image_digest=os.getenv("SANDBOX_IMAGE_DIGEST", "unknown"),
        )

    # Output nonce-framed result
    nonce = os.getenv("CT_NONCE", "unknown")
    print(f"@@CT:{nonce}@@{result.model_dump_json()}")
    return 0


def handle_triage(request: SandboxRequest) -> dict[str, object]:
    """Triaging: discover changed files, identify test targets, categorize changes."""
    workspace = Path(request.workspace)
    payload = request.stdin_payload

    # Get changed files from payload (provided by worker during CLONING phase)
    changed_files = payload.get("changed_files", [])
    head_sha = payload.get("head_sha", "")
    base_sha = payload.get("base_sha", "")

    # Categorize changed files
    python_files = [f for f in changed_files if f.endswith(".py")]
    config_exts = {".yaml", ".yml", ".toml", ".ini", ".cfg", ".json"}
    config_files = [f for f in changed_files if any(f.endswith(ext) for ext in config_exts)]
    doc_exts = {".md", ".rst", ".txt"}
    doc_files = [f for f in changed_files if any(f.endswith(ext) for ext in doc_exts)]
    other_files = [f for f in changed_files if f not in python_files + config_files + doc_files]

    # Determine test targets (simplified: test files adjacent to changed source files)
    test_targets: list[str] = []
    for py_file in python_files:
        # Look for corresponding test files
        base = py_file[:-3]  # Remove .py
        test_candidates = [
            f"tests/{base}_test.py",
            f"tests/test_{Path(py_file).name}",
            f"{base}_test.py",
            f"test_{Path(py_file).name}",
        ]
        for candidate in test_candidates:
            if (workspace / candidate).exists():
                test_targets.append(candidate)

    return {
        "changed_files": changed_files,
        "categories": {
            "python": python_files,
            "config": config_files,
            "docs": doc_files,
            "other": other_files,
        },
        "test_targets": list(set(test_targets)),  # deduplicate
        "head_sha": head_sha,
        "base_sha": base_sha,
        "language": "python" if python_files else "unknown",
    }


def handle_scan(request: SandboxRequest) -> dict[str, object]:
    """Static scanning: run semgrep, bandit, and other static analyzers."""
    workspace = Path(request.workspace)
    findings: list[dict[str, object]] = []

    # Run semgrep
    semgrep_result = run_child_process(
        argv=[
            "semgrep",
            "scan",
            "--config=auto",
            "--json",
            "--quiet",
            str(workspace),
        ],
        timeout_s=120,
        max_output_bytes=5_242_880,  # 5 MiB
    )
    _exit_code, stdout, _stderr, timed_out = semgrep_result

    if timed_out:
        findings.append({"tool": "semgrep", "error": "timeout"})
    elif stdout:
        try:
            semgrep_data = json.loads(stdout)
            for result in semgrep_data.get("results", []):
                findings.append(
                    {
                        "tool": "semgrep",
                        "rule_id": result.get("check_id"),
                        "path": result.get("path"),
                        "line": result.get("start", {}).get("line"),
                        "message": result.get("extra", {}).get("message"),
                        "severity": result.get("extra", {}).get("severity", "INFO").upper(),
                    }
                )
        except json.JSONDecodeError:
            findings.append({"tool": "semgrep", "error": "invalid_json_output"})

    # Run bandit
    bandit_result = run_child_process(
        argv=[
            "bandit",
            "-r",
            str(workspace),
            "-f",
            "json",
            "-q",
        ],
        timeout_s=120,
        max_output_bytes=5_242_880,  # 5 MiB
    )
    _exit_code, stdout, _stderr, timed_out = bandit_result

    if timed_out:
        findings.append({"tool": "bandit", "error": "timeout"})
    elif stdout:
        try:
            bandit_data = json.loads(stdout)
            for result in bandit_data.get("results", []):
                findings.append(
                    {
                        "tool": "bandit",
                        "rule_id": result.get("test_id"),
                        "path": result.get("filename"),
                        "line": result.get("line_number"),
                        "message": result.get("issue_text"),
                        "severity": result.get("issue_severity", "MEDIUM").upper(),
                    }
                )
        except json.JSONDecodeError:
            findings.append({"tool": "bandit", "error": "invalid_json_output"})

    # Count by severity
    severity_counts = {"HIGH": 0, "MEDIUM": 0, "LOW": 0, "INFO": 0}
    for f in findings:
        sev = f.get("severity", "INFO")
        if sev in severity_counts:
            severity_counts[sev] += 1

    return {
        "findings": findings,
        "summary": severity_counts,
        "tools_run": ["semgrep", "bandit"],
    }


def handle_prepare(request: SandboxRequest) -> dict[str, object]:
    """Prepare: install dependencies, setup test environment."""
    workspace = Path(request.workspace)
    payload = request.stdin_payload

    # Check for requirements files
    req_files: list[Path] = []
    for pattern in ["requirements*.txt", "pyproject.toml", "setup.py", "setup.cfg", "Pipfile"]:
        req_files.extend(workspace.glob(pattern))

    installed: list[str] = []
    failed: list[dict[str, str]] = []

    # Try to install with pip if requirements exist
    if req_files:
        for req_file in req_files:
            if req_file.name == "requirements.txt" or req_file.name.startswith("requirements"):
                result = run_child_process(
                    argv=["pip", "install", "-r", str(req_file), "--quiet"],
                    timeout_s=180,
                    max_output_bytes=10_485_760,  # 10 MiB
                )
                _exit_code, _stdout, stderr, timed_out = result
                if timed_out or _exit_code != 0:
                    failed.append({"file": str(req_file), "error": stderr or "install_failed"})
                else:
                    installed.append(str(req_file))

    # Also try pip install -e . if setup.py/pyproject.toml exists
    if (workspace / "pyproject.toml").exists() or (workspace / "setup.py").exists():
        result = run_child_process(
            argv=["pip", "install", "-e", ".", "--quiet"],
            timeout_s=180,
            max_output_bytes=10_485_760,
        )
        _exit_code, _stdout, _stderr, timed_out = result
        if timed_out or _exit_code != 0:
            failed.append({"file": "editable_install", "error": _stderr or "install_failed"})
        else:
            installed.append("editable_install")

    return {
        "requirements_files": [str(f) for f in req_files],
        "installed": installed,
        "failed": failed,
        "python_version": run_child_process(["python", "--version"], timeout_s=10)[1].strip(),
    }


def handle_run_tests(request: SandboxRequest) -> dict[str, object]:
    """Run tests: execute pytest with coverage on discovered test targets."""
    workspace = Path(request.workspace)
    payload = request.stdin_payload

    test_targets = payload.get("test_targets", [])
    coverage_threshold = payload.get("coverage_threshold", 80)

    # Build pytest command
    pytest_args = [
        "pytest",
        "-v",
        "--tb=short",
        "--json-report",
        "--json-report-file=/output/pytest_report.json",
    ]

    if test_targets:
        pytest_args.extend(test_targets)
    else:
        pytest_args.append(str(workspace))

    # Add coverage if requested
    if coverage_threshold > 0:
        pytest_args.extend(["--cov=.", f"--cov-fail-under={coverage_threshold}"])

    result = run_child_process(
        argv=pytest_args,
        cwd=str(workspace),
        timeout_s=300,
        max_output_bytes=20_971_520,  # 20 MiB
    )
    _exit_code, stdout, _stderr, timed_out = result

    # Parse pytest JSON report if available
    report_data = None
    report_path = Path("/output/pytest_report.json")
    if report_path.exists():
        with contextlib.suppress(Exception):
            report_data = json.loads(report_path.read_text())

    tests_run = 0
    tests_passed = 0
    tests_failed = 0
    coverage = 0.0

    if report_data:
        tests_run = report_data.get("summary", {}).get("total", 0)
        tests_passed = report_data.get("summary", {}).get("passed", 0)
        tests_failed = report_data.get("summary", {}).get("failed", 0)
        if "coverage" in report_data:
            coverage = report_data["coverage"].get("percent_covered", 0.0)

    return {
        "exit_code": _exit_code,
        "timed_out": timed_out,
        "tests_run": tests_run,
        "tests_passed": tests_passed,
        "tests_failed": tests_failed,
        "coverage": coverage,
        "coverage_threshold": coverage_threshold,
        "stdout_tail": stdout[-5000:] if stdout else "",
        "stderr_tail": _stderr[-5000:] if _stderr else "",
    }


def handle_mutate(request: SandboxRequest) -> dict[str, object]:
    """Mutation testing: run mutmut or similar to verify test quality."""
    workspace = Path(request.workspace)
    payload = request.stdin_payload

    # Use mutmut for mutation testing
    # First, discover test modules
    test_modules = payload.get("test_modules", [])

    if not test_modules:
        # Auto-discover
        test_modules = [str(p.relative_to(workspace)) for p in workspace.rglob("test_*.py")]

    result = run_child_process(
        argv=["mutmut", "run", "--paths-to-mutate=.", *test_modules],
        cwd=str(workspace),
        timeout_s=600,
        max_output_bytes=20_971_520,
    )
    _exit_code, stdout, _stderr, timed_out = result

    # Parse mutmut results
    mutmut_results: dict[str, dict[str, object]] | None = None
    results_path = workspace / ".mutmut-cache" / "results.json"
    if results_path.exists():
        with contextlib.suppress(Exception):
            mutmut_results = json.loads(results_path.read_text())

    killed = 0
    survived = 0
    timeout_count = 0
    error_count = 0

    if mutmut_results:
        for _, result_data in mutmut_results.items():
            status = result_data.get("status", "")
            if status == "killed":
                killed += 1
            elif status == "survived":
                survived += 1
            elif status == "timeout":
                timeout_count += 1
            elif status == "error":
                error_count += 1

    total = killed + survived + timeout_count + error_count
    mutation_score = (killed / total * 100) if total > 0 else 0.0

    return {
        "exit_code": _exit_code,
        "timed_out": timed_out,
        "total_mutants": total,
        "killed": killed,
        "survived": survived,
        "timeout": timeout_count,
        "error": error_count,
        "mutation_score": mutation_score,
        "stdout_tail": stdout[-5000:] if stdout else "",
        "stderr_tail": _stderr[-5000:] if _stderr else "",
    }


def handle_patch_check(request: SandboxRequest) -> dict[str, object]:
    """Patch verification: apply patch and verify tests pass."""
    workspace = Path(request.workspace)
    payload = request.stdin_payload

    patch_content = payload.get("patch", "")
    if not patch_content:
        return {"error": "No patch provided", "verified": False}

    # Write patch to file
    patch_file = workspace / "patch.diff"
    patch_file.write_text(patch_content)

    # Apply patch (dry-run first)
    result = run_child_process(
        argv=["git", "apply", "--check", str(patch_file)],
        cwd=str(workspace),
        timeout_s=30,
    )
    _exit_code, _stdout, stderr, _timed_out = result

    if _exit_code != 0:
        return {
            "verified": False,
            "reason": "patch_does_not_apply",
            "error": stderr,
        }

    # Actually apply the patch
    result = run_child_process(
        argv=["git", "apply", str(patch_file)],
        cwd=str(workspace),
        timeout_s=30,
    )
    _exit_code, _stdout, stderr, _timed_out = result

    if _exit_code != 0:
        return {
            "verified": False,
            "reason": "patch_apply_failed",
            "error": stderr,
        }

    # Run tests after patch
    test_result = run_child_process(
        argv=["pytest", "-x", "-q", "--tb=short"],
        cwd=str(workspace),
        timeout_s=180,
        max_output_bytes=10_485_760,
    )
    test_exit_code, test_stdout, test_stderr, test_timed_out = test_result

    return {
        "verified": test_exit_code == 0 and not test_timed_out,
        "patch_applied": True,
        "tests_exit_code": test_exit_code,
        "tests_timed_out": test_timed_out,
        "stdout_tail": test_stdout[-5000:] if test_stdout else "",
        "stderr_tail": test_stderr[-5000:] if test_stderr else "",
    }


if __name__ == "__main__":
    sys.exit(main())
