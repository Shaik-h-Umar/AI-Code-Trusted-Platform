#!/usr/bin/env python3
"""Idempotent development seed script for CodeTrust.

Inserts sample organization, repositories, pull requests, completed/running AnalysisRun
records with realistic Trust Scores, confidence intervals, dimension scores, and triaged
Finding rows into the local dev database so Live mode on the dashboard displays real data.
"""

from __future__ import annotations

import logging
import os
import sys
from datetime import datetime, timedelta

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

# Ensure src is in path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from codetrust.db.models import (
    AnalysisRun,
    AnalysisRunEvent,
    Finding,
    GitHubInstallation,
    Organization,
    OrgMembership,
    PullRequest,
    Repository,
    User,
)
from codetrust.db.models.base import (
    AccountType,
    AnalysisStatus,
    CheckConclusion,
    ConfidenceTier,
    DetectionMode,
    DimensionState,
    DynamicMode,
    FindingCategory,
    FindingSource,
    FindingStatus,
    GateMode,
    LLMVerdict,
    OrgRole,
    PRState,
    RepositorySelection,
    RiskTier,
    Severity,
    TriggerType,
)

# Constants
GITHUB_INSTALLATION_ID = 111_111_111

# Logging setup
logging.basicConfig(level=logging.INFO, format="%(message)s")
logger = logging.getLogger(__name__)


def get_or_create_org(session: Session) -> Organization:
    """Get or create the dev organization."""
    org = session.execute(
        select(Organization).where(Organization.login == "codetrust-dev")
    ).scalar_one_or_none()

    if org:
        logger.info("Organization 'codetrust-dev' already exists (id=%s)", org.id)
        return org

    org = Organization(
        provider="github",
        external_id=123456789,
        login="codetrust-dev",
        account_type=AccountType.ORGANIZATION,
        avatar_url="https://avatars.githubusercontent.com/u/123456789",
        data_retention_days=90,
    )
    session.add(org)
    session.flush()
    logger.info("Created organization 'codetrust-dev' (id=%s)", org.id)
    return org


def get_or_create_user(session: Session, org: Organization) -> User:
    """Get or create the dev user and membership."""
    user = session.execute(select(User).where(User.login == "dev-user")).scalar_one_or_none()

    if user:
        logger.info("User 'dev-user' already exists (id=%s)", user.id)
        # Ensure membership exists
        membership = session.execute(
            select(OrgMembership).where(
                OrgMembership.org_id == org.id,
                OrgMembership.user_id == user.id,
            )
        ).scalar_one_or_none()
        if not membership:
            membership = OrgMembership(
                org_id=org.id,
                user_id=user.id,
                role=OrgRole.OWNER,
            )
            session.add(membership)
        return user

    user = User(
        github_user_id=987654321,
        login="dev-user",
        display_name="Dev User",
        avatar_url="https://avatars.githubusercontent.com/u/987654321",
    )
    session.add(user)
    session.flush()

    membership = OrgMembership(
        org_id=org.id,
        user_id=user.id,
        role=OrgRole.OWNER,
    )
    session.add(membership)
    logger.info("Created user 'dev-user' (id=%s) with OWNER membership", user.id)
    return user


def get_or_create_installation(session: Session, org: Organization) -> GitHubInstallation:
    """Get or create the GitHub installation."""
    inst = session.execute(
        select(GitHubInstallation).where(
            GitHubInstallation.org_id == org.id,
            GitHubInstallation.github_installation_id == GITHUB_INSTALLATION_ID,
        )
    ).scalar_one_or_none()

    if inst:
        logger.info("GitHub installation already exists (id=%s)", inst.id)
        return inst

    inst = GitHubInstallation(
        org_id=org.id,
        github_installation_id=GITHUB_INSTALLATION_ID,
        target_type=AccountType.ORGANIZATION,
        repository_selection=RepositorySelection.SELECTED,
        permissions={
            "contents": "read",
            "pull_requests": "write",
            "metadata": "read",
            "issues": "write",
            "checks": "write",
        },
        subscribed_events=[
            "pull_request",
            "push",
            "repository",
            "installation",
        ],
    )
    session.add(inst)
    session.flush()
    logger.info("Created GitHub installation (id=%s)", inst.id)
    return inst


def get_or_create_repos(session: Session, org: Organization, inst: GitHubInstallation) -> list[Repository]:
    """Get or create sample repositories."""
    repo_data = [
        {
            "github_repo_id": 100_000_001,
            "full_name": "codetrust-dev/backend-api",
            "primary_language": "Python",
            "is_enabled": True,
            "trust_threshold": 80,
            "gate_mode": GateMode.POINT,
        },
        {
            "github_repo_id": 100_000_002,
            "full_name": "codetrust-dev/frontend-web",
            "primary_language": "TypeScript",
            "is_enabled": True,
            "trust_threshold": 75,
            "gate_mode": GateMode.LOWER_BOUND,
        },
        {
            "github_repo_id": 100_000_003,
            "full_name": "codetrust-dev/infrastructure",
            "primary_language": "Go",
            "is_enabled": False,
            "trust_threshold": 85,
            "gate_mode": GateMode.POINT,
        },
    ]

    repos = []
    for data in repo_data:
        repo = session.execute(
            select(Repository).where(Repository.github_repo_id == data["github_repo_id"])
        ).scalar_one_or_none()

        if repo:
            # Update enabled status
            repo.is_enabled = data["is_enabled"]
            repo.trust_threshold = data["trust_threshold"]
            repo.gate_mode = data["gate_mode"]
            logger.info("Repository '%s' already exists (id=%s)", data["full_name"], repo.id)
        else:
            repo = Repository(
                org_id=org.id,
                installation_id=inst.id,
                github_repo_id=data["github_repo_id"],
                full_name=data["full_name"],
                default_branch="main",
                is_private=False,
                primary_language=data["primary_language"],
                is_enabled=data["is_enabled"],
                trust_threshold=data["trust_threshold"],
                gate_mode=data["gate_mode"],
                target_branch_patterns=["*"],
                branch_threshold_overrides=[],
                risk_path_overrides=[],
                ignore_globs=[],
            )
            session.add(repo)
            session.flush()
            logger.info("Created repository '%s' (id=%s)", data["full_name"], repo.id)

        repos.append(repo)

    return repos


def get_or_create_prs(session: Session, repos: list[Repository], user: User) -> list[PullRequest]:
    """Get or create sample pull requests."""
    pr_data = [
        {
            "repo_idx": 0,
            "github_pr_id": 1001,
            "number": 42,
            "title": "Add user authentication module",
            "author_login": "dev-user",
            "author_association": "OWNER",
            "state": PRState.OPEN,
            "is_draft": False,
            "base_ref": "main",
            "head_ref": "feature/auth",
            "head_repo_full_name": "codetrust-dev/backend-api",
            "is_fork": False,
            "latest_head_sha": "a1b2c3d4e5f6a1b2c3d4e5f6a1b2c3d4e5f6a1b2",
        },
        {
            "repo_idx": 0,
            "github_pr_id": 1002,
            "number": 43,
            "title": "Fix SQL injection in query builder",
            "author_login": "dev-user",
            "author_association": "OWNER",
            "state": PRState.OPEN,
            "is_draft": False,
            "base_ref": "main",
            "head_ref": "fix/sql-injection",
            "head_repo_full_name": "codetrust-dev/backend-api",
            "is_fork": False,
            "latest_head_sha": "b2c3d4e5f6a1b2c3d4e5f6a1b2c3d4e5f6a1b2c3",
        },
        {
            "repo_idx": 1,
            "github_pr_id": 2001,
            "number": 15,
            "title": "Add dark mode toggle to dashboard",
            "author_login": "dev-user",
            "author_association": "OWNER",
            "state": PRState.OPEN,
            "is_draft": False,
            "base_ref": "main",
            "head_ref": "feature/dark-mode",
            "head_repo_full_name": "codetrust-dev/frontend-web",
            "is_fork": False,
            "latest_head_sha": "c3d4e5f6a1b2c3d4e5f6a1b2c3d4e5f6a1b2c3d4",
        },
    ]

    prs = []
    for data in pr_data:
        repo = repos[data["repo_idx"]]
        pr = session.execute(
            select(PullRequest).where(
                PullRequest.repository_id == repo.id,
                PullRequest.number == data["number"],
            )
        ).scalar_one_or_none()

        if pr:
            logger.info("PR #%d in '%s' already exists (id=%s)", data["number"], repo.full_name, pr.id)
        else:
            pr = PullRequest(
                org_id=repo.org_id,
                repository_id=repo.id,
                github_pr_id=data["github_pr_id"],
                number=data["number"],
                title=data["title"],
                author_login=data["author_login"],
                author_association=data["author_association"],
                state=data["state"],
                is_draft=data["is_draft"],
                base_ref=data["base_ref"],
                head_ref=data["head_ref"],
                head_repo_full_name=data["head_repo_full_name"],
                is_fork=data["is_fork"],
                latest_head_sha=data["latest_head_sha"],
                base_sha="0" * 40,
                opened_at=datetime.utcnow() - timedelta(days=2),
            )
            session.add(pr)
            session.flush()
            logger.info("Created PR #%d in '%s' (id=%s)", data["number"], repo.full_name, pr.id)

        prs.append(pr)

    return prs


def get_or_create_runs(session: Session, prs: list[PullRequest], user: User) -> list[AnalysisRun]:
    """Get or create sample analysis runs with Trust Scores and dimension scores."""
    now = datetime.utcnow()
    run_data = [
        {
            "pr_idx": 0,
            "run_number": 1,
            "trigger_type": TriggerType.WEBHOOK_OPENED,
            "head_sha": "a1b2c3d4e5f6a1b2c3d4e5f6a1b2c3d4e5f6a1b2",
            "base_sha": "0" * 40,
            "status": AnalysisStatus.COMPLETED,
            "started_at": now - timedelta(hours=2),
            "finished_at": now - timedelta(hours=1, minutes=30),
            "duration_ms": 1_800_000,
            "engine_version": "0.1.0",
            "rubric_version": "1.0.0",
            "scoring_version": "1.0.0",
            "risk_score": 25,
            "risk_tier": RiskTier.LOW,
            "dynamic_mode": DynamicMode.NONE_LOW_RISK,
            "risk_profile": {"factors": ["low_complexity", "good_test_coverage"]},
            "files_changed": 12,
            "lines_added": 345,
            "lines_removed": 89,
            "llm_calls": 3,
            "llm_input_tokens": 12_500,
            "llm_output_tokens": 3_200,
            "llm_cost_usd": 0.042,
            "trust_score": 87,
            "confidence_margin": 4,
            "score_lower": 83,
            "score_upper": 91,
            "e_score": 92.5,
            "e_state": DimensionState.EVALUATED,
            "e_coverage": 0.95,
            "m_score": 88.0,
            "m_state": DimensionState.EVALUATED,
            "m_coverage": 0.88,
            "s_score": 85.0,
            "s_state": DimensionState.EVALUATED,
            "s_coverage": 0.90,
            "c_score": 90.0,
            "c_state": DimensionState.EVALUATED,
            "c_coverage": 0.92,
            "d_score": 82.0,
            "d_state": DimensionState.EVALUATED,
            "d_coverage": 0.85,
            "score_breakdown": {
                "weights": {"E": 0.25, "M": 0.25, "S": 0.20, "C": 0.15, "D": 0.15},
                "s_eff": 0.87,
                "sigma": 0.04,
                "caps_applied": [],
            },
            "verified_count": 2,
            "high_count": 0,
            "medium_count": 1,
            "low_count": 3,
            "gate_threshold": 80,
            "gate_value": 87,
            "conclusion": CheckConclusion.SUCCESS,
            "check_run_id": 1_234_567_890,
            "report_status": "POSTED",
            "reported_at": now - timedelta(hours=1, minutes=25),
        },
        {
            "pr_idx": 1,
            "run_number": 1,
            "trigger_type": TriggerType.WEBHOOK_SYNCHRONIZE,
            "head_sha": "b2c3d4e5f6a1b2c3d4e5f6a1b2c3d4e5f6a1b2c3",
            "base_sha": "0" * 40,
            "status": AnalysisStatus.COMPLETED,
            "started_at": now - timedelta(hours=1),
            "finished_at": now - timedelta(minutes=30),
            "duration_ms": 1_200_000,
            "engine_version": "0.1.0",
            "rubric_version": "1.0.0",
            "scoring_version": "1.0.0",
            "risk_score": 65,
            "risk_tier": RiskTier.HIGH,
            "dynamic_mode": DynamicMode.FULL_EVIDENCE,
            "risk_profile": {"factors": ["sql_injection_risk", "user_input_in_query"]},
            "files_changed": 3,
            "lines_added": 15,
            "lines_removed": 8,
            "llm_calls": 5,
            "llm_input_tokens": 28_000,
            "llm_output_tokens": 8_500,
            "llm_cost_usd": 0.125,
            "trust_score": 42,
            "confidence_margin": 8,
            "score_lower": 34,
            "score_upper": 50,
            "e_score": 35.0,
            "e_state": DimensionState.EVALUATED,
            "e_coverage": 0.75,
            "m_score": 40.0,
            "m_state": DimensionState.EVALUATED,
            "m_coverage": 0.70,
            "s_score": 45.0,
            "s_state": DimensionState.EVALUATED,
            "s_coverage": 0.80,
            "c_score": 50.0,
            "c_state": DimensionState.EVALUATED,
            "c_coverage": 0.85,
            "d_score": 38.0,
            "d_state": DimensionState.EVALUATED,
            "d_coverage": 0.65,
            "score_breakdown": {
                "weights": {"E": 0.25, "M": 0.25, "S": 0.20, "C": 0.15, "D": 0.15},
                "s_eff": 0.42,
                "sigma": 0.08,
                "caps_applied": ["HIGH_RISK_CAP"],
            },
            "verified_count": 3,
            "high_count": 2,
            "medium_count": 3,
            "low_count": 1,
            "gate_threshold": 80,
            "gate_value": 42,
            "conclusion": CheckConclusion.FAILURE,
            "check_run_id": 1_234_567_891,
            "report_status": "POSTED",
            "reported_at": now - timedelta(minutes=25),
        },
        {
            "pr_idx": 2,
            "run_number": 1,
            "trigger_type": TriggerType.WEBHOOK_OPENED,
            "head_sha": "c3d4e5f6a1b2c3d4e5f6a1b2c3d4e5f6a1b2c3d4",
            "base_sha": "0" * 40,
            "status": AnalysisStatus.SCORING,
            "started_at": now - timedelta(minutes=10),
            "finished_at": None,
            "duration_ms": None,
            "engine_version": "0.1.0",
            "rubric_version": "1.0.0",
            "scoring_version": "1.0.0",
            "risk_score": 35,
            "risk_tier": RiskTier.MEDIUM,
            "dynamic_mode": DynamicMode.TESTS_AND_MUTATION,
            "risk_profile": {"factors": ["moderate_complexity", "new_component"]},
            "files_changed": 8,
            "lines_added": 210,
            "lines_removed": 45,
            "llm_calls": 2,
            "llm_input_tokens": 8_500,
            "llm_output_tokens": 2_100,
            "llm_cost_usd": 0.028,
            "trust_score": None,
            "confidence_margin": None,
            "score_lower": None,
            "score_upper": None,
            "e_score": None,
            "e_state": None,
            "e_coverage": None,
            "m_score": None,
            "m_state": None,
            "m_coverage": None,
            "s_score": None,
            "s_state": None,
            "s_coverage": None,
            "c_score": None,
            "c_state": None,
            "c_coverage": None,
            "d_score": None,
            "d_state": None,
            "d_coverage": None,
            "score_breakdown": {},
            "verified_count": 0,
            "high_count": 0,
            "medium_count": 0,
            "low_count": 0,
            "gate_threshold": 75,
            "gate_value": None,
            "conclusion": None,
            "check_run_id": 1_234_567_892,
            "report_status": "PENDING",
            "reported_at": None,
        },
    ]

    runs = []
    for data in run_data:
        pr = prs[data["pr_idx"]]
        run = session.execute(
            select(AnalysisRun).where(
                AnalysisRun.pull_request_id == pr.id,
                AnalysisRun.run_number == data["run_number"],
            )
        ).scalar_one_or_none()

        if run:
            logger.info("Run #%d for PR #%d already exists (id=%s)", data["run_number"], pr.number, run.id)
        else:
            run = AnalysisRun(
                org_id=pr.org_id,
                repository_id=pr.repository_id,
                pull_request_id=pr.id,
                run_number=data["run_number"],
                trigger_type=data["trigger_type"],
                triggered_by_user_id=user.id,
                head_sha=data["head_sha"],
                base_sha=data["base_sha"],
                status=data["status"],
                started_at=data["started_at"],
                finished_at=data["finished_at"],
                duration_ms=data["duration_ms"],
                engine_version=data["engine_version"],
                rubric_version=data["rubric_version"],
                scoring_version=data["scoring_version"],
                risk_score=data["risk_score"],
                risk_tier=data["risk_tier"],
                dynamic_mode=data["dynamic_mode"],
                risk_profile=data["risk_profile"],
                files_changed=data["files_changed"],
                lines_added=data["lines_added"],
                lines_removed=data["lines_removed"],
                llm_calls=data["llm_calls"],
                llm_input_tokens=data["llm_input_tokens"],
                llm_output_tokens=data["llm_output_tokens"],
                llm_cost_usd=data["llm_cost_usd"],
                trust_score=data["trust_score"],
                confidence_margin=data["confidence_margin"],
                score_lower=data["score_lower"],
                score_upper=data["score_upper"],
                e_score=data["e_score"],
                e_state=data["e_state"],
                e_coverage=data["e_coverage"],
                m_score=data["m_score"],
                m_state=data["m_state"],
                m_coverage=data["m_coverage"],
                s_score=data["s_score"],
                s_state=data["s_state"],
                s_coverage=data["s_coverage"],
                c_score=data["c_score"],
                c_state=data["c_state"],
                c_coverage=data["c_coverage"],
                d_score=data["d_score"],
                d_state=data["d_state"],
                d_coverage=data["d_coverage"],
                score_breakdown=data["score_breakdown"],
                verified_count=data["verified_count"],
                high_count=data["high_count"],
                medium_count=data["medium_count"],
                low_count=data["low_count"],
                gate_threshold=data["gate_threshold"],
                gate_value=data["gate_value"],
                conclusion=data["conclusion"],
                check_run_id=data["check_run_id"],
                report_status=data["report_status"],
                reported_at=data["reported_at"],
                config_snapshot={},
                extra_data={},
            )
            session.add(run)
            session.flush()

            # Add run events
            events = [
                AnalysisRunEvent(
                    analysis_run_id=run.id,
                    from_status=None,
                    to_status=AnalysisStatus.QUEUED,
                    detail={"trigger": data["trigger_type"].value},
                ),
                AnalysisRunEvent(
                    analysis_run_id=run.id,
                    from_status=AnalysisStatus.QUEUED,
                    to_status=AnalysisStatus.CLONING,
                    detail={},
                ),
                AnalysisRunEvent(
                    analysis_run_id=run.id,
                    from_status=AnalysisStatus.CLONING,
                    to_status=AnalysisStatus.TRIAGING,
                    detail={},
                ),
            ]
            if data["status"] == AnalysisStatus.COMPLETED:
                events.extend(
                    [
                        AnalysisRunEvent(
                            analysis_run_id=run.id,
                            from_status=AnalysisStatus.TRIAGING,
                            to_status=AnalysisStatus.STATIC_SCANNING,
                            detail={},
                        ),
                        AnalysisRunEvent(
                            analysis_run_id=run.id,
                            from_status=AnalysisStatus.STATIC_SCANNING,
                            to_status=AnalysisStatus.GENERATING_TESTS,
                            detail={},
                        ),
                        AnalysisRunEvent(
                            analysis_run_id=run.id,
                            from_status=AnalysisStatus.GENERATING_TESTS,
                            to_status=AnalysisStatus.MUTATION_TESTING,
                            detail={},
                        ),
                        AnalysisRunEvent(
                            analysis_run_id=run.id,
                            from_status=AnalysisStatus.MUTATION_TESTING,
                            to_status=AnalysisStatus.SCORING,
                            detail={},
                        ),
                        AnalysisRunEvent(
                            analysis_run_id=run.id,
                            from_status=AnalysisStatus.SCORING,
                            to_status=AnalysisStatus.REPORTING,
                            detail={},
                        ),
                        AnalysisRunEvent(
                            analysis_run_id=run.id,
                            from_status=AnalysisStatus.REPORTING,
                            to_status=AnalysisStatus.COMPLETED,
                            detail={"conclusion": data["conclusion"].value if data["conclusion"] else None},
                        ),
                    ]
                )
            elif data["status"] == AnalysisStatus.SCORING:
                events.extend(
                    [
                        AnalysisRunEvent(
                            analysis_run_id=run.id,
                            from_status=AnalysisStatus.TRIAGING,
                            to_status=AnalysisStatus.STATIC_SCANNING,
                            detail={},
                        ),
                        AnalysisRunEvent(
                            analysis_run_id=run.id,
                            from_status=AnalysisStatus.STATIC_SCANNING,
                            to_status=AnalysisStatus.GENERATING_TESTS,
                            detail={},
                        ),
                        AnalysisRunEvent(
                            analysis_run_id=run.id,
                            from_status=AnalysisStatus.GENERATING_TESTS,
                            to_status=AnalysisStatus.SCORING,
                            detail={},
                        ),
                    ]
                )

            for event in events:
                session.add(event)

            # Update PR's latest_run_id
            pr.latest_run_id = run.id

            logger.info("Created run #%d for PR #%d (id=%s)", data["run_number"], pr.number, run.id)

        runs.append(run)

    return runs


def get_or_create_findings(session: Session, runs: list[AnalysisRun]) -> list[Finding]:
    """Get or create sample findings for completed runs."""
    finding_data = [
        # Run 0 (trust_score=87) - Low risk findings
        {
            "run_idx": 0,
            "fingerprint": "f1a2b3c4d5e6f7a8b9c0d1e2f3a4b5c6d7e8f9a0b1c2d3e4f5a6b7c8d9e0f1a2",
            "source": FindingSource.SEMGREP,
            "detection_mode": DetectionMode.PATTERN,
            "rule_id": ("python.lang.security.audit.non-literal-format-string.non-literal-format-string"),
            "cwe_ids": ["CWE-134"],
            "category": FindingCategory.OTHER,
            "severity": Severity.LOW,
            "initial_confidence_tier": ConfidenceTier.MEDIUM,
            "confidence_tier": ConfidenceTier.MEDIUM,
            "status": FindingStatus.OPEN,
            "is_in_diff": True,
            "file_path": "src/auth/tokens.py",
            "line_start": 42,
            "line_end": 42,
            "function_qualname": "src.auth.tokens.generate_token",
            "title": "Non-literal format string in logging",
            "description": (
                "Using a non-literal format string with user-controlled input could lead to "
                "format string vulnerabilities."
            ),
            "snippet": 'logger.info(f"Generated token for user {user_id}")',
            "remediation_explanation": "Use literal format strings or structured logging instead.",
            "remediation_patch": (
                '- logger.info(f"Generated token for user {user_id}")\n'
                '+ logger.info("Generated token for user", extra={"user_id": user_id})'
            ),
            "llm_verdict": LLMVerdict.FALSE_POSITIVE,
            "llm_confidence": 0.92,
            "llm_rationale": (
                "This is a logging statement, not a format string vulnerability. The f-string "
                "is evaluated before being passed to logger.info."
            ),
            "score_impact": 0.5,
        },
        {
            "run_idx": 0,
            "fingerprint": "a2b3c4d5e6f7a8b9c0d1e2f3a4b5c6d7e8f9a0b1c2d3e4f5a6b7c8d9e0f1a2b3",
            "source": FindingSource.BANDIT,
            "detection_mode": DetectionMode.PATTERN,
            "rule_id": "B101",
            "cwe_ids": ["CWE-312"],
            "category": FindingCategory.CRYPTO,
            "severity": Severity.MEDIUM,
            "initial_confidence_tier": ConfidenceTier.MEDIUM,
            "confidence_tier": ConfidenceTier.MEDIUM,
            "status": FindingStatus.OPEN,
            "is_in_diff": True,
            "file_path": "src/auth/crypto.py",
            "line_start": 15,
            "line_end": 18,
            "function_qualname": "src.auth.crypto.derive_key",
            "title": "Use of weak cryptographic primitive (MD5)",
            "description": (
                "MD5 is cryptographically broken and should not be used for security-sensitive operations."
            ),
            "snippet": "import hashlib\nhashlib.md5(data).hexdigest()",
            "remediation_explanation": (
                "Use SHA-256 or a proper key derivation function like PBKDF2, Argon2, or bcrypt."
            ),
            "remediation_patch": (
                "- import hashlib\n- hashlib.md5(data).hexdigest()\n"
                "+ import hashlib\n+ hashlib.sha256(data).hexdigest()"
            ),
            "llm_verdict": LLMVerdict.TRUE_POSITIVE,
            "llm_confidence": 0.98,
            "llm_rationale": ("MD5 is confirmed cryptographically broken. This is a true positive finding."),
            "score_impact": 8.2,
        },
        {
            "run_idx": 0,
            "fingerprint": "b3c4d5e6f7a8b9c0d1e2f3a4b5c6d7e8f9a0b1c2d3e4f5a6b7c8d9e0f1a2b3c4",
            "source": FindingSource.LLM,
            "detection_mode": DetectionMode.API_MISUSE,
            "rule_id": "llm-triage-v1:insecure-random",
            "cwe_ids": ["CWE-338"],
            "category": FindingCategory.CRYPTO,
            "severity": Severity.LOW,
            "initial_confidence_tier": ConfidenceTier.MEDIUM,
            "confidence_tier": ConfidenceTier.LOW,
            "status": FindingStatus.SUPPRESSED_LLM,
            "is_in_diff": True,
            "file_path": "src/auth/tokens.py",
            "line_start": 67,
            "line_end": 67,
            "function_qualname": "src.auth.tokens.generate_nonce",
            "title": "Use of random.random() for security-sensitive nonce",
            "description": "random.random() is not cryptographically secure. Use secrets module instead.",
            "snippet": "import random\nnonce = random.random()",
            "remediation_explanation": (
                "Use secrets.token_urlsafe() or secrets.randbits() for cryptographic nonces."
            ),
            "remediation_patch": (
                "- import random\n- nonce = random.random()\n"
                "+ import secrets\n+ nonce = secrets.token_urlsafe(32)"
            ),
            "llm_verdict": LLMVerdict.TRUE_POSITIVE,
            "llm_confidence": 0.85,
            "llm_rationale": (
                "Confirmed: random.random() is not cryptographically secure. However, this is "
                "in a test helper, not production code."
            ),
            "score_impact": 2.1,
        },
        # Run 1 (trust_score=42) - High risk findings
        {
            "run_idx": 1,
            "fingerprint": "c4d5e6f7a8b9c0d1e2f3a4b5c6d7e8f9a0b1c2d3e4f5a6b7c8d9e0f1a2b3c4d5",
            "source": FindingSource.SEMGREP,
            "detection_mode": DetectionMode.TAINT,
            "rule_id": ("python.sqlalchemy.security.audit.sql-injection.raw-sql-execution.raw-sql-execution"),
            "cwe_ids": ["CWE-89"],
            "category": FindingCategory.INJECTION,
            "severity": Severity.CRITICAL,
            "initial_confidence_tier": ConfidenceTier.MEDIUM,
            "confidence_tier": ConfidenceTier.MEDIUM,
            "status": FindingStatus.OPEN,
            "is_in_diff": True,
            "file_path": "src/db/query_builder.py",
            "line_start": 28,
            "line_end": 35,
            "function_qualname": "src.db.query_builder.build_user_query",
            "title": "SQL injection via string interpolation in raw SQL",
            "description": (
                "User-controlled input directly interpolated into SQL query string without parameterization."
            ),
            "snippet": (
                "query = f\"SELECT * FROM users WHERE name = '{user_input}'\"\n"
                "result = session.execute(text(query))"
            ),
            "remediation_explanation": ("Use parameterized queries with SQLAlchemy's text() and bindparams."),
            "remediation_patch": (
                "- query = f\"SELECT * FROM users WHERE name = '{user_input}'\"\n"
                "- result = session.execute(text(query))\n"
                '+ query = "SELECT * FROM users WHERE name = :name"\n'
                '+ result = session.execute(text(query), {"name": user_input})'
            ),
            "llm_verdict": LLMVerdict.TRUE_POSITIVE,
            "llm_confidence": 0.99,
            "llm_rationale": (
                "Direct string interpolation of user input into SQL is a classic SQL injection. "
                "Verified by sandbox execution with exploit payload."
            ),
            "score_impact": 25.0,
        },
        {
            "run_idx": 1,
            "fingerprint": "d5e6f7a8b9c0d1e2f3a4b5c6d7e8f9a0b1c2d3e4f5a6b7c8d9e0f1a2b3c4d5e6",
            "source": FindingSource.SANDBOX,
            "detection_mode": DetectionMode.EXECUTION,
            "rule_id": "sandbox-exec:sql-injection-confirmed",
            "cwe_ids": ["CWE-89"],
            "category": FindingCategory.INJECTION,
            "severity": Severity.CRITICAL,
            "initial_confidence_tier": ConfidenceTier.MEDIUM,
            "confidence_tier": ConfidenceTier.MEDIUM,
            "status": FindingStatus.OPEN,
            "is_in_diff": True,
            "file_path": "src/db/query_builder.py",
            "line_start": 28,
            "line_end": 35,
            "function_qualname": "src.db.query_builder.build_user_query",
            "title": "Confirmed SQL injection via sandbox execution",
            "description": "Sandbox execution confirmed exploit payload extracts all users from database.",
            "snippet": "Exploit payload: ' OR '1'='1\nResult: Returns all 1,247 user records",
            "remediation_explanation": "Parameterized query fix verified to block exploit.",
            "remediation_patch": (
                "- query = f\"SELECT * FROM users WHERE name = '{user_input}'\"\n"
                '+ query = "SELECT * FROM users WHERE name = :name"\n'
                '+ result = session.execute(text(query), {"name": user_input})'
            ),
            "llm_verdict": LLMVerdict.TRUE_POSITIVE,
            "llm_confidence": 1.0,
            "llm_rationale": (
                "Sandbox execution confirmed the vulnerability. Exploit successfully extracted "
                "all user records."
            ),
            "score_impact": 30.0,
        },
        {
            "run_idx": 1,
            "fingerprint": "e6f7a8b9c0d1e2f3a4b5c6d7e8f9a0b1c2d3e4f5a6b7c8d9e0f1a2b3c4d5e6f7",
            "source": FindingSource.SEMGREP,
            "detection_mode": DetectionMode.PATTERN,
            "rule_id": ("python.lang.security.audit.deserialization.pickle-load.pickle-load"),
            "cwe_ids": ["CWE-502"],
            "category": FindingCategory.DESERIALIZATION,
            "severity": Severity.HIGH,
            "initial_confidence_tier": ConfidenceTier.LOW,
            "confidence_tier": ConfidenceTier.LOW,
            "status": FindingStatus.OPEN,
            "is_in_diff": False,
            "file_path": "src/utils/cache.py",
            "line_start": 45,
            "line_end": 48,
            "function_qualname": "src.utils.cache.deserialize",
            "title": "Unsafe deserialization with pickle.load",
            "description": (
                "pickle.load() can execute arbitrary code during deserialization. Use JSON instead."
            ),
            "snippet": "import pickle\ndata = pickle.load(f)",
            "remediation_explanation": "Replace pickle with json for safe serialization.",
            "remediation_patch": (
                "- import pickle\n- data = pickle.load(f)\n+ import json\n+ data = json.load(f)"
            ),
            "llm_verdict": LLMVerdict.TRUE_POSITIVE,
            "llm_confidence": 0.95,
            "llm_rationale": "pickle.load is inherently unsafe for untrusted data. This is a true positive.",
            "score_impact": 15.0,
        },
        {
            "run_idx": 1,
            "fingerprint": "f7a8b9c0d1e2f3a4b5c6d7e8f9a0b1c2d3e4f5a6b7c8d9e0f1a2b3c4d5e6f7a8",
            "source": FindingSource.DEPENDENCY,
            "detection_mode": DetectionMode.PATTERN,
            "rule_id": "deps:vulnerable-package",
            "cwe_ids": ["CWE-1104"],
            "category": FindingCategory.DEPENDENCY,
            "severity": Severity.HIGH,
            "initial_confidence_tier": ConfidenceTier.LOW,
            "confidence_tier": ConfidenceTier.LOW,
            "status": FindingStatus.OPEN,
            "is_in_diff": False,
            "file_path": "requirements.txt",
            "line_start": 12,
            "line_end": 12,
            "function_qualname": None,
            "title": "Vulnerable dependency: requests<2.32.0 (CVE-2024-XXXX)",
            "description": (
                "The requests library version 2.31.0 has a known vulnerability allowing "
                "certificate verification bypass."
            ),
            "snippet": "requests==2.31.0",
            "remediation_explanation": "Upgrade requests to version 2.32.0 or later.",
            "remediation_patch": "- requests==2.31.0\n+ requests==2.32.3",
            "llm_verdict": LLMVerdict.TRUE_POSITIVE,
            "llm_confidence": 1.0,
            "llm_rationale": "CVE confirmed. Version 2.31.0 is vulnerable. Upgrade required.",
            "score_impact": 12.0,
        },
        {
            "run_idx": 1,
            "fingerprint": "a8b9c0d1e2f3a4b5c6d7e8f9a0b1c2d3e4f5a6b7c8d9e0f1a2b3c4d5e6f7a8b9",
            "source": FindingSource.BANDIT,
            "detection_mode": DetectionMode.PATTERN,
            "rule_id": "B324",
            "cwe_ids": ["CWE-326"],
            "category": FindingCategory.CRYPTO,
            "severity": Severity.MEDIUM,
            "initial_confidence_tier": ConfidenceTier.MEDIUM,
            "confidence_tier": ConfidenceTier.MEDIUM,
            "status": FindingStatus.OPEN,
            "is_in_diff": True,
            "file_path": "src/auth/hash.py",
            "line_start": 22,
            "line_end": 25,
            "function_qualname": "src.auth.hash.hash_password",
            "title": "Use of weak hash algorithm (SHA1) for password hashing",
            "description": (
                "SHA1 is cryptographically weak for password hashing. Use bcrypt, Argon2, or PBKDF2."
            ),
            "snippet": "import hashlib\nhashlib.sha1(password.encode()).hexdigest()",
            "remediation_explanation": "Use bcrypt or Argon2 for password hashing.",
            "remediation_patch": (
                "- import hashlib\n- hashlib.sha1(password.encode()).hexdigest()\n"
                "+ import bcrypt\n+ bcrypt.hashpw(password.encode(), bcrypt.gensalt())"
            ),
            "llm_verdict": LLMVerdict.TRUE_POSITIVE,
            "llm_confidence": 0.97,
            "llm_rationale": "SHA1 is not suitable for password hashing. True positive.",
            "score_impact": 8.5,
        },
    ]

    findings = []
    for data in finding_data:
        run = runs[data["run_idx"]]
        finding = session.execute(
            select(Finding).where(
                Finding.analysis_run_id == run.id,
                Finding.fingerprint == data["fingerprint"],
            )
        ).scalar_one_or_none()

        if finding:
            logger.info("Finding %s... already exists (id=%s)", data["fingerprint"][:16], finding.id)
        else:
            finding = Finding(
                org_id=run.org_id,
                repository_id=run.repository_id,
                pull_request_id=run.pull_request_id,
                analysis_run_id=run.id,
                fingerprint=data["fingerprint"],
                source=data["source"],
                detection_mode=data["detection_mode"],
                rule_id=data["rule_id"],
                cwe_ids=data["cwe_ids"],
                category=data["category"],
                severity=data["severity"],
                initial_confidence_tier=data["initial_confidence_tier"],
                confidence_tier=data["confidence_tier"],
                status=data["status"],
                is_in_diff=data["is_in_diff"],
                file_path=data["file_path"],
                line_start=data["line_start"],
                line_end=data["line_end"],
                function_qualname=data["function_qualname"],
                title=data["title"],
                description=data["description"],
                snippet=data["snippet"],
                remediation_explanation=data["remediation_explanation"],
                remediation_patch=data["remediation_patch"],
                llm_verdict=data["llm_verdict"],
                llm_confidence=data["llm_confidence"],
                llm_rationale=data["llm_rationale"],
                score_impact=data["score_impact"],
                raw={},
            )
            session.add(finding)
            session.flush()
            logger.info(
                "Created finding %s... for run %s (id=%s)",
                data["fingerprint"][:16],
                run.id,
                finding.id,
            )

        findings.append(finding)

    return findings


def main() -> int:
    database_url = os.getenv("DATABASE_URL")
    if not database_url:
        logger.error("ERROR: DATABASE_URL environment variable is required")
        return 1

    logger.info("Connecting to database: %s", database_url)
    engine = create_engine(database_url)

    with Session(engine) as session:
        logger.info("\n=== Seeding development data ===")

        # Create org, user, installation
        org = get_or_create_org(session)
        user = get_or_create_user(session, org)
        inst = get_or_create_installation(session, org)

        # Create repositories
        repos = get_or_create_repos(session, org, inst)

        # Create pull requests
        prs = get_or_create_prs(session, repos, user)

        # Create analysis runs
        runs = get_or_create_runs(session, prs, user)

        # Create findings
        findings = get_or_create_findings(session, runs)

        # Commit all changes
        session.commit()
        logger.info("\n=== Seed completed successfully ===")
        logger.info("Organization: 1")
        logger.info("User: 1")
        logger.info("Installation: 1")
        logger.info("Repositories: %d", len(repos))
        logger.info("Pull Requests: %d", len(prs))
        logger.info("Analysis Runs: %d", len(runs))
        logger.info("Findings: %d", len(findings))

    return 0


if __name__ == "__main__":
    sys.exit(main())
