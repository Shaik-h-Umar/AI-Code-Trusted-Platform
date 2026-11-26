"""GitHub App webhook routes for CodeTrust API."""

from __future__ import annotations

import fnmatch
from datetime import datetime
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Header, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from codetrust.api.deps import DbSession
from codetrust.config import get_settings
from codetrust.db.models.base import AnalysisStatus, PRState, TriggerType
from codetrust.db.models.github import GitHubInstallation, PullRequest, Repository
from codetrust.db.models.runs import AnalysisRun
from codetrust.domain.webhooks import (
    extract_installation_id,
    extract_pull_request_info,
    extract_repository_info,
    map_event_to_trigger_type,
    parse_github_event,
    should_process_pr_event,
    verify_signature,
)

router = APIRouter(prefix="/webhooks", tags=["webhooks"])


@router.post("/github", summary="Receive GitHub App webhooks")
async def github_webhook(
    request: Request,
    db: DbSession,
    x_hub_signature_256: str | None = Header(default=None, alias="X-Hub-Signature-256"),
    x_github_event: str = Header(alias="X-GitHub-Event"),
    x_github_delivery: str = Header(alias="X-GitHub-Delivery"),
) -> dict[str, Any]:
    """Receive and process GitHub App webhooks.

    Verifies HMAC-SHA256 signature, parses payload, and enqueues analysis runs
    for relevant pull request events.

    Args:
        request: FastAPI request object.
        db: Database session dependency.
        x_hub_signature_256: GitHub HMAC-SHA256 signature header.
        x_github_event: GitHub event type header.
        x_github_delivery: GitHub delivery ID header.

    Returns:
        Response indicating webhook processing result.
    """
    # Verify signature and get raw body
    body = await verify_signature(request, x_hub_signature_256)

    # Parse and validate payload
    try:
        payload = parse_github_event(body, x_github_event, x_github_delivery)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Payload parsing failed: {e}",
        ) from e

    event = payload["_github_event"]
    delivery_id = payload["_github_delivery"]

    # Handle different event types
    if event == "installation":
        return await handle_installation_event(payload, db)

    if event == "installation_repositories":
        return await handle_installation_repositories_event(payload, db)

    if event == "pull_request":
        return await handle_pull_request_event(payload, db, delivery_id)

    if event == "check_run":
        return await handle_check_run_event(payload, db, delivery_id)

    if event == "ping":
        return {"status": "ok", "event": "ping"}

    # Acknowledge but don't process unhandled events
    return {"status": "acknowledged", "event": event, "action": payload.get("action")}


async def handle_installation_event(payload: dict[str, Any], db: Session) -> dict[str, Any]:
    """Handle GitHub App installation events (created, deleted, suspend, unsuspend)."""
    action = payload.get("action")
    installation_id = extract_installation_id(payload)

    if not installation_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Missing installation ID in payload",
        )

    if action == "created":
        # Installation created - we would typically create an org and link it
        # For now, just acknowledge
        return {"status": "installation_created", "installation_id": installation_id}

    elif action == "deleted":
        # Installation deleted - mark as uninstalled
        stmt = select(GitHubInstallation).where(GitHubInstallation.github_installation_id == installation_id)
        installation = db.execute(stmt).scalar_one_or_none()
        if installation:
            installation.uninstalled_at = datetime.utcnow()
            db.commit()
        return {"status": "installation_deleted", "installation_id": installation_id}

    elif action in ("suspend", "unsuspend"):
        stmt = select(GitHubInstallation).where(GitHubInstallation.github_installation_id == installation_id)
        installation = db.execute(stmt).scalar_one_or_none()
        if installation:
            installation.suspended_at = datetime.utcnow() if action == "suspend" else None
            db.commit()
        return {"status": f"installation_{action}ed", "installation_id": installation_id}

    return {"status": "acknowledged", "action": action}


async def handle_installation_repositories_event(payload: dict[str, Any], db: Session) -> dict[str, Any]:
    """Handle repositories added/removed from installation."""
    action = payload.get("action")
    installation_id = extract_installation_id(payload)
    repositories_added = payload.get("repositories_added", [])
    repositories_removed = payload.get("repositories_removed", [])

    if not installation_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Missing installation ID in payload",
        )

    # Get the installation to find the org_id
    stmt_install = select(GitHubInstallation).where(
        GitHubInstallation.github_installation_id == installation_id
    )
    installation = db.execute(stmt_install).scalar_one_or_none()
    if not installation:
        return {"status": "installation_not_found", "installation_id": installation_id}

    org_id = installation.org_id

    if action == "added":
        for repo_data in repositories_added:
            await upsert_repository(db, org_id, installation.id, repo_data)
    elif action == "removed":
        for repo_data in repositories_removed:
            github_repo_id = repo_data.get("id")
            if github_repo_id:
                stmt_repo = select(Repository).where(
                    Repository.org_id == org_id,
                    Repository.github_repo_id == github_repo_id,
                )
                repo = db.execute(stmt_repo).scalar_one_or_none()
                if repo:
                    repo.removed_at = datetime.utcnow()
                    db.commit()

    return {"status": "repositories_updated", "action": action}


async def upsert_repository(
    db: Session,
    org_id: UUID,
    installation_id: UUID,
    repo_data: dict[str, Any],
) -> Repository:
    """Insert or update a repository from GitHub webhook data."""
    github_repo_id = repo_data.get("id")
    full_name = repo_data.get("full_name")

    if not github_repo_id or not full_name:
        raise ValueError("Missing required repository fields")

    stmt = select(Repository).where(
        Repository.org_id == org_id,
        Repository.github_repo_id == github_repo_id,
    )
    repo = db.execute(stmt).scalar_one_or_none()

    if repo:
        # Update existing
        repo.full_name = full_name
        repo.default_branch = repo_data.get("default_branch", "main")
        repo.is_private = repo_data.get("private", True)
        repo.primary_language = repo_data.get("language")
        repo.removed_at = None  # Re-added
        repo.updated_at = datetime.utcnow()
    else:
        # Create new
        repo = Repository(
            org_id=org_id,
            installation_id=installation_id,
            github_repo_id=github_repo_id,
            full_name=full_name,
            default_branch=repo_data.get("default_branch", "main"),
            is_private=repo_data.get("private", True),
            primary_language=repo_data.get("language"),
        )
        db.add(repo)

    db.commit()
    db.refresh(repo)
    return repo


async def handle_pull_request_event(
    payload: dict[str, Any],
    db: Session,
    delivery_id: str,
) -> dict[str, Any]:
    """Handle pull request events and enqueue analysis runs."""
    action = payload.get("action")
    result: dict[str, Any] = {}

    # Check if we should process this event
    if not should_process_pr_event(payload):
        return {"status": "ignored", "event": "pull_request", "action": action}

    # Extract repository info
    github_repo_id, _full_name = extract_repository_info(payload)
    if not github_repo_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Missing repository info in payload",
        )

    # Find the repository
    stmt = select(Repository).where(Repository.github_repo_id == github_repo_id)
    repository = db.execute(stmt).scalar_one_or_none()
    if not repository:
        return {"status": "repository_not_found", "github_repo_id": github_repo_id}

    # Check if repository is enabled
    if not repository.is_enabled:
        return {"status": "repo_disabled", "repository_id": str(repository.id)}

    # Extract PR info
    pr_info = extract_pull_request_info(payload)
    if not pr_info:
        return {"status": "no_pr_info", "action": action}

    # Find or create PR record
    pr = await upsert_pull_request(db, repository, pr_info)

    # Check skip conditions (draft, fork policy, branch patterns)
    skip_reason = _check_skip_conditions(pr_info, repository)
    if skip_reason:
        result = {"status": skip_reason, "pr_id": str(pr.id)}
    else:
        # Map event to trigger type
        trigger_type = map_event_to_trigger_type("pull_request", action)
        if trigger_type:
            run = await create_analysis_run(db, repository, pr, trigger_type)
            result = {
                "status": "enqueued",
                "run_id": str(run.id),
                "pr_id": str(pr.id),
                "trigger_type": trigger_type.value,
            }
        else:
            result = {"status": "unhandled_action", "action": action}

    return result


def _check_skip_conditions(pr_info: dict[str, Any], repository: Repository) -> str | None:
    """Check if PR should be skipped based on repository settings.

    Returns:
        Skip reason string if should skip, None if should process.
    """
    if pr_info["is_draft"] and not repository.analyze_drafts:
        return "skipped_draft"

    if pr_info["is_fork"] and not repository.execute_fork_prs:
        return "skipped_fork"

    base_ref = pr_info["base_ref"]
    if not matches_branch_patterns(base_ref, repository.target_branch_patterns):
        return "branch_pattern_mismatch"

    return None


async def upsert_pull_request(
    db: Session,
    repository: Repository,
    pr_info: dict[str, Any],
) -> PullRequest:
    """Insert or update a pull request from webhook data."""
    github_pr_id = pr_info["github_pr_id"]
    number = pr_info["number"]

    stmt = select(PullRequest).where(PullRequest.github_pr_id == github_pr_id)
    pr = db.execute(stmt).scalar_one_or_none()

    if pr:
        # Update existing
        pr.title = pr_info["title"]
        pr.state = PRState(pr_info["state"] or "OPEN")
        pr.is_draft = pr_info["is_draft"]
        pr.base_ref = pr_info["base_ref"]
        pr.head_ref = pr_info["head_ref"]
        pr.head_repo_full_name = pr_info["head_repo_full_name"]
        pr.is_fork = pr_info["is_fork"]
        pr.latest_head_sha = pr_info["head_sha"]
        pr.author_login = pr_info["author_login"]
        pr.author_association = pr_info["author_association"]
        pr.opened_at = parse_datetime(pr_info["opened_at"])
        pr.closed_at = parse_datetime(pr_info["closed_at"])
        pr.merged_at = parse_datetime(pr_info["merged_at"])
        pr.updated_at = datetime.utcnow()
    else:
        # Create new
        pr = PullRequest(
            org_id=repository.org_id,
            repository_id=repository.id,
            github_pr_id=github_pr_id,
            number=number,
            title=pr_info["title"],
            author_login=pr_info["author_login"],
            author_association=pr_info["author_association"],
            state=PRState(pr_info["state"] or "OPEN"),
            is_draft=pr_info["is_draft"],
            base_ref=pr_info["base_ref"],
            head_ref=pr_info["head_ref"],
            head_repo_full_name=pr_info["head_repo_full_name"],
            is_fork=pr_info["is_fork"],
            latest_head_sha=pr_info["head_sha"],
            opened_at=parse_datetime(pr_info["opened_at"]),
            closed_at=parse_datetime(pr_info["closed_at"]),
            merged_at=parse_datetime(pr_info["merged_at"]),
        )
        db.add(pr)

    db.commit()
    db.refresh(pr)
    return pr


def parse_datetime(dt_str: str | None) -> datetime | None:
    """Parse ISO format datetime string."""
    if not dt_str:
        return None
    try:
        return datetime.fromisoformat(dt_str.replace("Z", "+00:00"))
    except (ValueError, AttributeError):
        return None


def matches_branch_patterns(branch: str, patterns: list[str]) -> bool:
    """Check if branch matches any of the target branch patterns."""
    return any(fnmatch.fnmatch(branch, pattern) for pattern in patterns)


async def create_analysis_run(
    db: Session,
    repository: Repository,
    pr: PullRequest,
    trigger_type: TriggerType,
) -> AnalysisRun:
    """Create a new analysis run for the pull request."""
    settings = get_settings()

    # Determine run_number (increment for this PR)
    stmt = (
        select(AnalysisRun.run_number)
        .where(AnalysisRun.pull_request_id == pr.id)
        .order_by(AnalysisRun.run_number.desc())
        .limit(1)
    )
    last_run_number = db.execute(stmt).scalar_one_or_none()
    run_number = (last_run_number or 0) + 1

    # Get base_sha from the base ref (would need GitHub API in real implementation)
    base_sha = None

    run = AnalysisRun(
        org_id=repository.org_id,
        repository_id=repository.id,
        pull_request_id=pr.id,
        run_number=run_number,
        trigger_type=trigger_type,
        head_sha=pr.latest_head_sha,
        base_sha=base_sha,
        base_ref=pr.base_ref,
        head_ref=pr.head_ref,
        engine_version=settings.engine_version,
        rubric_version="1.0",
        scoring_version="1.0",
        config_snapshot={},
        deadline_at=datetime.utcnow(),
    )
    db.add(run)
    db.commit()
    db.refresh(run)

    # Update PR's latest_run_id
    pr.latest_run_id = run.id
    db.commit()

    return run


async def handle_check_run_event(
    payload: dict[str, Any],
    db: Session,
    delivery_id: str,
) -> dict[str, Any]:
    """Handle check_run events (e.g., rerequested)."""
    action = payload.get("action")
    check_run = payload.get("check_run", {})

    if action != "rerequested":
        return {"status": "acknowledged", "action": action}

    # Extract run ID from check_run external_id or find by PR
    external_id = check_run.get("external_id")
    if external_id:
        # Find the analysis run by external_id
        stmt = select(AnalysisRun).where(AnalysisRun.id == external_id)
        run = db.execute(stmt).scalar_one_or_none()
        if run:
            # Re-trigger the run (reset status to QUEUED)
            run.status = AnalysisStatus.QUEUED
            run.error_code = None
            run.error_detail = None
            run.started_at = None
            run.finished_at = None
            db.commit()
            return {"status": "requeued", "run_id": str(run.id)}

    return {"status": "run_not_found", "external_id": external_id}
