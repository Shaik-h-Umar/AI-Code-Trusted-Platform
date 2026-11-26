"""GitHub App webhook handling for CodeTrust.

This module provides HMAC-SHA256 signature verification for GitHub webhooks
and payload parsing for relevant event types.
"""

from __future__ import annotations

import hmac
import json
import logging
from typing import Any
from uuid import UUID

from fastapi import Header, HTTPException, Request, status
from sqlalchemy import select

from codetrust.config import get_settings
from codetrust.db.models.base import TriggerType
from codetrust.db.models.github import GitHubInstallation
from codetrust.db.session import get_db

logger = logging.getLogger(__name__)


class WebhookVerificationError(Exception):
    """Raised when webhook signature verification fails."""

    pass


class WebhookPayloadError(Exception):
    """Raised when webhook payload is invalid or missing required fields."""

    pass


async def verify_signature(
    request: Request,
    x_hub_signature_256: str | None = None,
) -> bytes:
    """Verify GitHub webhook HMAC-SHA256 signature.

    Args:
        request: The incoming FastAPI request.
        x_hub_signature_256: The X-Hub-Signature-256 header from GitHub.

    Returns:
        The raw request body as bytes.

    Raises:
        HTTPException: If signature verification fails.
    """
    settings = get_settings()
    webhook_secret = settings.get_webhook_secret_bytes()

    if not webhook_secret:
        logger.warning("No webhook secret configured, skipping signature verification")
        body = await request.body()
        return body

    if not x_hub_signature_256:
        logger.warning("Missing X-Hub-Signature-256 header")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing X-Hub-Signature-256 header",
        )

    # GitHub sends signature as "sha256=<hex_digest>"
    try:
        algo, received_sig = x_hub_signature_256.split("=", 1)
    except ValueError as e:
        logger.warning("Invalid X-Hub-Signature-256 format")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid X-Hub-Signature-256 format",
        ) from e

    if algo != "sha256":
        logger.warning("Unsupported signature algorithm: %s", algo)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Unsupported signature algorithm: {algo}",
        )

    body = await request.body()

    # Compute expected signature using constant-time comparison
    expected_sig = hmac.new(webhook_secret, body, "sha256").hexdigest()

    if not hmac.compare_digest(expected_sig, received_sig):
        logger.warning("Webhook signature verification failed")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid webhook signature",
        )

    return body


def parse_github_event(
    body: bytes,
    x_github_event: str = Header(alias="X-GitHub-Event"),
    x_github_delivery: str = Header(alias="X-GitHub-Delivery"),
) -> dict[str, Any]:
    """Parse and validate GitHub webhook payload.

    Args:
        body: Raw request body from verify_signature.
        x_github_event: The X-GitHub-Event header.
        x_github_delivery: The X-GitHub-Delivery header (unique delivery ID).

    Returns:
        Parsed payload with metadata.

    Raises:
        HTTPException: If payload is invalid JSON or missing required fields.
    """
    try:
        payload: dict[str, Any] = json.loads(body.decode("utf-8"))
    except json.JSONDecodeError as e:
        logger.warning("Invalid JSON in webhook payload: %s", e)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid JSON payload",
        ) from e

    if not x_github_event:
        logger.warning("Missing X-GitHub-Event header")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Missing X-GitHub-Event header",
        )

    # Add metadata to payload
    payload["_github_event"] = x_github_event
    payload["_github_delivery"] = x_github_delivery

    return payload


def extract_installation_id(payload: dict[str, Any]) -> int | None:
    """Extract GitHub installation ID from webhook payload.

    Args:
        payload: Parsed webhook payload.

    Returns:
        Installation ID if present, None otherwise.
    """
    installation = payload.get("installation")
    if installation and isinstance(installation, dict):
        return installation.get("id")
    return None


def extract_repository_info(payload: dict[str, Any]) -> tuple[int | None, str | None]:
    """Extract repository ID and full name from webhook payload.

    Args:
        payload: Parsed webhook payload.

    Returns:
        Tuple of (github_repo_id, full_name) or (None, None) if not present.
    """
    repo = payload.get("repository")
    if repo and isinstance(repo, dict):
        return repo.get("id"), repo.get("full_name")
    return None, None


def extract_pull_request_info(payload: dict[str, Any]) -> dict[str, Any] | None:
    """Extract pull request information from webhook payload.

    Args:
        payload: Parsed webhook payload.

    Returns:
        Dict with PR info (number, github_pr_id, title, etc.) or None if not a PR event.
    """
    pr = payload.get("pull_request")
    if not pr or not isinstance(pr, dict):
        return None

    return {
        "number": pr.get("number"),
        "github_pr_id": pr.get("id"),
        "title": pr.get("title", ""),
        "state": pr.get("state"),
        "is_draft": pr.get("draft", False),
        "base_ref": pr.get("base", {}).get("ref"),
        "head_ref": pr.get("head", {}).get("ref"),
        "head_sha": pr.get("head", {}).get("sha"),
        "head_repo_full_name": pr.get("head", {}).get("repo", {}).get("full_name"),
        "author_login": pr.get("user", {}).get("login"),
        "author_association": payload.get("sender", {}).get("type", "NONE"),
        "is_fork": pr.get("head", {}).get("repo", {}).get("fork", False),
        "opened_at": pr.get("created_at"),
        "updated_at": pr.get("updated_at"),
        "closed_at": pr.get("closed_at"),
        "merged_at": pr.get("merged_at"),
    }


_EVENT_TRIGGER_MAP: dict[str, dict[str, TriggerType]] = {
    "pull_request": {
        "opened": TriggerType.WEBHOOK_OPENED,
        "synchronize": TriggerType.WEBHOOK_SYNCHRONIZE,
        "reopened": TriggerType.WEBHOOK_REOPENED,
        "ready_for_review": TriggerType.WEBHOOK_READY,
    },
    "check_run": {
        "rerequested": TriggerType.CHECK_RERUN,
    },
}


def map_event_to_trigger_type(event: str, action: str | None = None) -> TriggerType | None:
    """Map GitHub event/action to internal TriggerType.

    Args:
        event: GitHub event name (e.g., "pull_request").
        action: GitHub action (e.g., "opened", "synchronize").

    Returns:
        Corresponding TriggerType or None if not handled.
    """
    if action is None:
        return None
    return _EVENT_TRIGGER_MAP.get(event, {}).get(action)


def should_process_pr_event(payload: dict[str, Any]) -> bool:
    """Determine if a pull request event should trigger analysis.

    Args:
        payload: Parsed webhook payload for a pull_request event.

    Returns:
        True if the event should trigger analysis, False otherwise.
    """
    action = payload.get("action")
    allowed_actions = {"opened", "synchronize", "reopened", "ready_for_review"}
    return action in allowed_actions


async def get_org_id_for_installation(installation_id: int) -> UUID | None:
    """Look up organization ID for a GitHub installation.

    Args:
        installation_id: GitHub installation ID.

    Returns:
        Organization UUID if found, None otherwise.
    """
    with get_db() as session:  # No tenant context needed for this lookup
        stmt = select(GitHubInstallation.org_id).where(
            GitHubInstallation.github_installation_id == installation_id
        )
        result = session.execute(stmt).scalar_one_or_none()
        return result
