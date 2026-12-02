"""GitHub OAuth authentication routes for CodeTrust API."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import secrets
import time
from datetime import UTC, datetime, timedelta
from typing import Any, cast
from uuid import UUID, uuid4

import httpx
from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response, status
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.orm import Session

from codetrust.api.deps import get_db
from codetrust.config import get_settings
from codetrust.db.models.base import AccountType, GateMode, OrgRole, RepositorySelection
from codetrust.db.models.github import GitHubInstallation, Repository
from codetrust.db.models.orgs import Organization, OrgMembership, User, UserSession
from codetrust.github.client import get_github_client

router = APIRouter(prefix="/auth", tags=["auth"])

# Constants
OAUTH_STATE_COOKIE_NAME = "oauth_state"
SESSION_COOKIE_NAME = "ct_session"
STATE_TTL_SECONDS = 600  # 10 minutes
SESSION_IDLE_HOURS = 8
SESSION_ABSOLUTE_DAYS = 7
_BASE64_PADDING = 4
_TOKEN_PARTS = 2
_GITHUB_API_PER_PAGE = 100


# ---- Pydantic Schemas ----

class AuthUser(BaseModel):
    """Authenticated user response."""

    id: UUID
    github_user_id: int
    login: str
    display_name: str | None = None
    avatar_url: str | None = None
    org_id: UUID
    org_login: str
    org_avatar_url: str | None = None
    role: str

    model_config = ConfigDict(from_attributes=True)


class AuthMeResponse(BaseModel):
    """Response for /auth/me endpoint."""

    user: AuthUser | None = None
    authenticated: bool


class GitHubInstallationResponse(BaseModel):
    """GitHub App installation response."""

    id: UUID
    github_installation_id: int
    target_type: str
    repository_selection: str
    account_login: str
    account_avatar_url: str | None = None
    suspended_at: datetime | None = None

    model_config = ConfigDict(from_attributes=True)


class RepositoryResponse(BaseModel):
    """Repository response for installation repositories."""

    id: UUID
    github_repo_id: int
    full_name: str
    is_private: bool
    default_branch: str
    primary_language: str | None = None
    is_enabled: bool
    trust_threshold: int
    gate_mode: str

    model_config = ConfigDict(from_attributes=True)


class SyncRepositoriesRequest(BaseModel):
    """Request to sync selected repositories."""

    repository_ids: list[UUID]


class SyncRepositoriesResponse(BaseModel):
    """Response for repository sync."""

    synced: int
    skipped: int
    repositories: list[RepositoryResponse]


# ---- Session Token Helpers ----

def _get_signing_key() -> bytes:
    """Get the session signing key from settings."""
    settings = get_settings()
    if not settings.session_signing_key:
        raise RuntimeError("SESSION_SIGNING_KEY not configured")
    return settings.session_signing_key.get_secret_value().encode()


def _sign_token(payload: dict[str, Any]) -> str:
    """Sign a payload with HMAC-SHA256 and return base64url encoded token."""
    key = _get_signing_key()
    payload_bytes = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode()
    signature = hmac.new(key, payload_bytes, hashlib.sha256).digest()
    # Combine payload and signature, then base64url encode
    token_data = payload_bytes + b"." + signature
    return base64.urlsafe_b64encode(token_data).decode().rstrip("=")


def _verify_token(token: str) -> dict[str, Any] | None:
    """Verify a signed token and return payload if valid."""
    try:
        # Add padding if needed
        padding = _BASE64_PADDING - (len(token) % _BASE64_PADDING)
        if padding != _BASE64_PADDING:
            token += "=" * padding
        decoded = base64.urlsafe_b64decode(token.encode())
    except Exception:
        return None

    # Split payload and signature
    parts = decoded.split(b".", 1)
    if len(parts) != _TOKEN_PARTS:
        return None

    payload_bytes, signature = parts
    key = _get_signing_key()
    expected_signature = hmac.new(key, payload_bytes, hashlib.sha256).digest()

    if not hmac.compare_digest(signature, expected_signature):
        return None

    try:
        parsed = json.loads(payload_bytes)
        if isinstance(parsed, dict):
            # Check expiration
            exp = parsed.get("exp")
            if exp is not None and exp < time.time():
                return None
            return cast("dict[str, Any]", parsed)
    except Exception:  # noqa: S110 - Invalid token format, return None
        pass
    return None


def _create_session_token(user_id: UUID, org_id: UUID, session_id: UUID) -> str:
    """Create a signed session token."""
    settings = get_settings()
    exp = datetime.now(UTC) + timedelta(days=settings.session_absolute_days)
    payload = {
        "user_id": str(user_id),
        "org_id": str(org_id),
        "session_id": str(session_id),
        "exp": int(exp.timestamp()),
        "iat": int(time.time()),
    }
    return _sign_token(payload)


def _hash_token(token: str) -> bytes:
    """Create SHA256 hash of token for storage."""
    return hashlib.sha256(token.encode()).digest()


def _generate_csrf_token() -> bytes:
    """Generate a CSRF token hash for storage."""
    return secrets.token_bytes(32)


def _verify_csrf_token(csrf_token: str, csrf_hash: bytes) -> bool:
    """Verify CSRF token against stored hash."""
    token_hash = hashlib.sha256(csrf_token.encode()).digest()
    return hmac.compare_digest(token_hash, csrf_hash)


# ---- OAuth State Helpers ----

def _create_oauth_state() -> str:
    """Generate a random OAuth state parameter."""
    return secrets.token_urlsafe(32)


def _set_oauth_state_cookie(response: Response, state: str) -> None:
    """Set OAuth state cookie (short-lived, secure)."""
    settings = get_settings()
    response.set_cookie(
        key=OAUTH_STATE_COOKIE_NAME,
        value=state,
        max_age=STATE_TTL_SECONDS,
        httponly=True,
        secure=settings.app_env == "production",
        samesite="lax",
        path="/auth/github",
    )


def _get_and_clear_oauth_state(request: Request, response: Response) -> str | None:
    """Get and clear OAuth state cookie."""
    state = request.cookies.get(OAUTH_STATE_COOKIE_NAME)
    response.delete_cookie(OAUTH_STATE_COOKIE_NAME, path="/auth/github")
    return state


def _set_session_cookie(response: Response, session_token: str, csrf_token: str) -> None:
    """Set session and CSRF cookies."""
    settings = get_settings()
    max_age = settings.session_absolute_days * 24 * 60 * 60

    # Session cookie
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=session_token,
        max_age=max_age,
        httponly=True,
        secure=settings.app_env == "production",
        samesite="lax",
        path="/",
    )

    # CSRF cookie (accessible to JS for header)
    response.set_cookie(
        key="ct_csrf",
        value=csrf_token,
        max_age=max_age,
        httponly=False,  # JS needs to read this for X-CSRF-Token header
        secure=settings.app_env == "production",
        samesite="lax",
        path="/",
    )


def _clear_session_cookies(response: Response) -> None:
    """Clear session and CSRF cookies."""
    settings = get_settings()
    secure = settings.app_env == "production"
    response.delete_cookie(SESSION_COOKIE_NAME, path="/", secure=secure, samesite="lax")
    response.delete_cookie("ct_csrf", path="/", secure=secure, samesite="lax")


async def _get_current_session(  # noqa: PLR0911
    request: Request,
    db: Session,
    ct_session: str | None = Cookie(default=None, alias=SESSION_COOKIE_NAME),
) -> tuple[UserSession, User, Organization] | None:
    """Get current session from cookie, return (session, user, org) if valid."""
    if not ct_session:
        return None

    payload = _verify_token(ct_session)
    if not payload:
        return None

    # Check expiration
    exp = payload.get("exp", 0)
    if exp < time.time():
        return None

    session_id = UUID(payload.get("session_id", ""))
    user_id = UUID(payload.get("user_id", ""))
    org_id = UUID(payload.get("org_id", ""))

    # Verify session in database
    stmt = select(UserSession).where(UserSession.id == session_id)
    session = db.execute(stmt).scalar_one_or_none()

    if not session:
        return None

    if session.revoked_at is not None:
        return None

    if session.expires_at < datetime.now(UTC):
        return None

    if session.user_id != user_id:
        return None

    # Update last_seen_at
    session.last_seen_at = datetime.now(UTC)
    db.commit()

    # Load user and org
    user = db.get(User, user_id)
    org = db.get(Organization, org_id)

    if not user or not org:
        return None

    if user.deleted_at or org.deleted_at:
        return None

    return session, user, org


# ---- GitHub API Helpers ----

async def _exchange_code_for_token(code: str) -> dict[str, Any]:
    """Exchange OAuth code for access token."""
    settings = get_settings()
    async with httpx.AsyncClient() as client:
        resp = await client.post(
            "https://github.com/login/oauth/access_token",
            data={
                "client_id": settings.github_oauth_client_id,
                "client_secret": settings.github_oauth_client_secret.get_secret_value()
                if settings.github_oauth_client_secret
                else "",
                "code": code,
                "redirect_uri": f"{settings.app_base_url}/auth/github/callback",
            },
            headers={"Accept": "application/json"},
            timeout=10.0,
        )
        resp.raise_for_status()
        data = resp.json()

        if "error" in data:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"GitHub OAuth error: {data.get('error_description', data['error'])}",
            )

        if isinstance(data, dict):
            return cast("dict[str, Any]", data)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Invalid response from GitHub OAuth",
        )


async def _fetch_github_user(access_token: str) -> dict[str, Any]:
    """Fetch authenticated user from GitHub API."""
    async with httpx.AsyncClient() as client:
        resp = await client.get(
            "https://api.github.com/user",
            headers={
                "Authorization": f"Bearer {access_token}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
            },
            timeout=10.0,
        )
        resp.raise_for_status()
        data = resp.json()
        if isinstance(data, dict):
            return cast("dict[str, Any]", data)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Invalid response from GitHub API",
        )


async def _fetch_github_user_emails(access_token: str) -> list[dict[str, Any]]:
    """Fetch user emails from GitHub API.

    Returns empty list if the endpoint returns 403 (insufficient permissions)
    or 404 (not found), which can happen when the GitHub App lacks
    the 'user:email' permission or the user has no public emails.
    """
    logger = logging.getLogger(__name__)

    async with httpx.AsyncClient() as client:
        resp = await client.get(
            "https://api.github.com/user/emails",
            headers={
                "Authorization": f"Bearer {access_token}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
            },
            timeout=10.0,
        )
        if resp.status_code in (403, 404):
            logger.warning(
                "GitHub /user/emails returned %s; falling back to user profile email",
                resp.status_code,
            )
            return []
        resp.raise_for_status()
        data = resp.json()
        if isinstance(data, list):
            return cast("list[dict[str, Any]]", data)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Invalid response from GitHub API",
        )


async def _fetch_user_installations(access_token: str) -> list[dict[str, Any]]:
    """Fetch GitHub App installations for the user."""
    async with httpx.AsyncClient() as client:
        resp = await client.get(
            "https://api.github.com/user/installations",
            headers={
                "Authorization": f"Bearer {access_token}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
            },
            timeout=10.0,
        )
        resp.raise_for_status()
        data = resp.json()
        if isinstance(data, dict):
            installations = data.get("installations", [])
            if isinstance(installations, list):
                return cast("list[dict[str, Any]]", installations)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Invalid response from GitHub API",
        )


async def _fetch_installation_repositories(access_token: str, installation_id: int) -> list[dict[str, Any]]:
    """Fetch repositories for a GitHub App installation."""
    async with httpx.AsyncClient() as client:
        all_repos: list[dict[str, Any]] = []
        page = 1
        while True:
            resp = await client.get(
                f"https://api.github.com/user/installations/{installation_id}/repositories",
                headers={
                    "Authorization": f"Bearer {access_token}",
                    "Accept": "application/vnd.github+json",
                    "X-GitHub-Api-Version": "2022-11-28",
                },
                params={"page": page, "per_page": _GITHUB_API_PER_PAGE},
                timeout=10.0,
            )
            resp.raise_for_status()
            data = resp.json()
            if isinstance(data, dict):
                repos = data.get("repositories", [])
                if isinstance(repos, list):
                    all_repos.extend(cast("list[dict[str, Any]]", repos))
            if len(repos) < _GITHUB_API_PER_PAGE:
                break
            page += 1
        return all_repos


async def _discover_and_upsert_installation_repositories(
    db: Session,
    installation: GitHubInstallation,
    org: Organization,
) -> list[Repository]:
    """Discover repositories from GitHub API and upsert them into the database.

    Uses the GitHub App client to get an installation token and fetch repositories
    from GET /installation/repositories (handling pagination). Upserts each repository
    while preserving existing enabled/gate_threshold/gate_mode settings.

    Returns list of upserted repositories. On GitHub API failure, logs error and
    returns existing repositories from the database.
    """
    logger = logging.getLogger(__name__)

    try:
        client = get_github_client()
        github_installation_id = installation.github_installation_id

        # Fetch all repositories from GitHub API with pagination
        all_repos: list[dict[str, Any]] = []
        page = 1
        while True:
            response = await client._request_with_retry(
                "GET",
                "/installation/repositories",
                github_installation_id,
                params={"page": page, "per_page": _GITHUB_API_PER_PAGE},
            )
            data = response.json()
            if isinstance(data, dict):
                repos = data.get("repositories", [])
                if isinstance(repos, list):
                    all_repos.extend(cast("list[dict[str, Any]]", repos))
            if len(repos) < _GITHUB_API_PER_PAGE:
                break
            page += 1

        # Upsert each repository
        upserted_repos = []
        for repo_data in all_repos:
            github_repo_id = repo_data.get("id")
            if not github_repo_id:
                continue

            full_name = repo_data.get("full_name", "")
            if not full_name:
                continue

            default_branch = repo_data.get("default_branch", "main")
            is_private = repo_data.get("private", False)
            primary_language = repo_data.get("language")

            # Check if repository already exists
            stmt = select(Repository).where(
                Repository.github_repo_id == github_repo_id,
                Repository.removed_at.is_(None),
            )
            existing_repo = db.execute(stmt).scalar_one_or_none()

            if existing_repo:
                # Update existing repository - preserve enabled/gate_threshold/gate_mode
                existing_repo.full_name = full_name
                existing_repo.default_branch = default_branch
                existing_repo.is_private = is_private
                existing_repo.primary_language = primary_language
                existing_repo.installation_id = installation.id
                existing_repo.org_id = org.id
                existing_repo.updated_at = datetime.now(UTC)
                existing_repo.removed_at = None  # Restore if previously removed
                upserted_repos.append(existing_repo)
            else:
                # Create new repository with defaults (enabled=False)
                new_repo = Repository(
                    org_id=org.id,
                    installation_id=installation.id,
                    github_repo_id=github_repo_id,
                    full_name=full_name,
                    default_branch=default_branch,
                    is_private=is_private,
                    primary_language=primary_language,
                    is_enabled=False,  # Default new repos to disabled
                    trust_threshold=80,  # Default threshold
                    gate_mode=GateMode.POINT,  # Default gate mode
                )
                db.add(new_repo)
                db.flush()
                upserted_repos.append(new_repo)

        db.commit()
        for repo in upserted_repos:
            db.refresh(repo)

        return upserted_repos

    except Exception:
        # Graceful fallback: log error and return existing repositories from DB
        logger.exception(
            "Failed to discover repositories from GitHub API for installation %s; "
            "falling back to database",
            installation.github_installation_id,
        )
        stmt = select(Repository).where(
            Repository.installation_id == installation.id,
            Repository.removed_at.is_(None),
        ).order_by(Repository.full_name)
        return list(db.execute(stmt).scalars().all())


# ---- Organization/User Management Helpers ----

async def _get_or_create_org(db: Session, github_org_data: dict[str, Any]) -> Organization:
    """Get or create organization from GitHub org/user data."""
    github_id = github_org_data["id"]
    login = github_org_data["login"]
    account_type = AccountType(github_org_data.get("type", "User").upper())
    avatar_url = github_org_data.get("avatar_url")

    stmt = select(Organization).where(
        Organization.provider == "github", Organization.external_id == github_id
    )
    org = db.execute(stmt).scalar_one_or_none()

    if org:
        # Update fields
        org.login = login
        org.account_type = account_type
        org.avatar_url = avatar_url
        org.updated_at = datetime.now(UTC)
    else:
        org = Organization(
            provider="github",
            external_id=github_id,
            login=login,
            account_type=account_type,
            avatar_url=avatar_url,
        )
        db.add(org)
        db.flush()

    return org


async def _get_or_create_user(
    db: Session, github_user_data: dict[str, Any], emails: list[dict[str, Any]]
) -> User:
    """Get or create user from GitHub user data."""
    github_user_id = github_user_data["id"]
    login = github_user_data["login"]
    display_name = github_user_data.get("name")
    avatar_url = github_user_data.get("avatar_url")

    # Determine user email with fallback logic:
    # 1. Primary verified email from /user/emails
    # 2. Public email from user profile (github_user_data.get("email"))
    # 3. Fallback noreply email based on GitHub login
    primary_email: str | None = None
    for email in emails:
        if email.get("primary") and email.get("verified"):
            primary_email = email.get("email")
            break

    if not primary_email:
        primary_email = github_user_data.get("email")

    if not primary_email:
        primary_email = f"{login}@users.noreply.github.com"

    stmt = select(User).where(User.github_user_id == github_user_id)
    user = db.execute(stmt).scalar_one_or_none()

    if user:
        user.login = login
        user.display_name = display_name
        user.avatar_url = avatar_url
        user.last_login_at = datetime.now(UTC)
        user.updated_at = datetime.now(UTC)
        # Note: email encryption would go here if we implement it
    else:
        user = User(
            github_user_id=github_user_id,
            login=login,
            display_name=display_name,
            avatar_url=avatar_url,
            last_login_at=datetime.now(UTC),
        )
        db.add(user)
        db.flush()

    return user


async def _ensure_membership(
    db: Session, user: User, org: Organization, role: OrgRole = OrgRole.MEMBER
) -> OrgMembership:
    """Ensure user has membership in organization."""
    stmt = select(OrgMembership).where(
        OrgMembership.org_id == org.id, OrgMembership.user_id == user.id
    )
    membership = db.execute(stmt).scalar_one_or_none()

    if not membership:
        membership = OrgMembership(org_id=org.id, user_id=user.id, role=role)
        db.add(membership)
        db.flush()
    elif membership.role != role:
        membership.role = role

    return membership


async def _create_user_session(
    db: Session,
    user: User,
    org: Organization,
    request: Request,
) -> tuple[UserSession, str, str]:
    """Create a new user session and return (session, session_token, csrf_token)."""
    settings = get_settings()
    session_id = uuid4()
    csrf_token = secrets.token_urlsafe(32)

    # Create session token
    session_token = _create_session_token(user.id, org.id, session_id)
    token_hash = _hash_token(session_token)
    csrf_hash = _hash_token(csrf_token)

    # Calculate expiry
    expires_at = datetime.now(UTC) + timedelta(days=settings.session_absolute_days)

    session = UserSession(
        id=session_id,
        user_id=user.id,
        token_hash=token_hash,
        csrf_hash=csrf_hash,
        oauth_state_used=True,
        user_agent=request.headers.get("user-agent"),
        last_seen_at=datetime.now(UTC),
        expires_at=expires_at,
    )
    db.add(session)
    db.commit()
    db.refresh(session)

    return session, session_token, csrf_token


# ---- GitHub App Installation Discovery ----

async def _fetch_app_installations() -> list[dict[str, Any]]:
    """Fetch all GitHub App installations using App JWT authentication.

    Returns list of installation dicts from GitHub API.
    Note: GET /app/installations returns a top-level JSON list directly,
    unlike GET /user/installations which wraps it in {"installations": [...]}.
    """
    try:
        client = get_github_client()
        # Use the GitHub App client to fetch all installations
        # GET /app/installations requires App JWT
        jwt_token = client._get_jwt()
        response = await client.http_client.get(
            "/app/installations",
            headers={"Authorization": f"Bearer {jwt_token}"},
        )
        response.raise_for_status()
        data = response.json()
        if isinstance(data, list):
            # GitHub returns a top-level list for /app/installations
            return cast("list[dict[str, Any]]", data)
        if isinstance(data, dict):
            # Handle wrapped response format (e.g., {"installations": [...]})
            installations = data.get("installations", [])
            if isinstance(installations, list):
                return cast("list[dict[str, Any]]", installations)
        return []
    except Exception:
        # Log error but don't fail - we'll fall back to DB
        logger = logging.getLogger(__name__)
        logger.exception("Failed to fetch app installations from GitHub API")
        return []


async def _upsert_installations(
    db: Session,
    org: Organization,
    installations_data: list[dict[str, Any]],
) -> list[GitHubInstallation]:
    """Upsert GitHub App installations into the database for the given organization."""
    upserted = []
    for inst_data in installations_data:
        github_installation_id = inst_data.get("id")
        if not github_installation_id:
            continue

        # Check if installation already exists for this org
        stmt = select(GitHubInstallation).where(
            GitHubInstallation.org_id == org.id,
            GitHubInstallation.github_installation_id == github_installation_id,
        )
        installation = db.execute(stmt).scalar_one_or_none()

        # Parse target type
        target_type_str = inst_data.get("target_type", "User").upper()
        try:
            target_type = AccountType(target_type_str)
        except ValueError:
            target_type = AccountType.USER

        # Parse repository selection
        repo_selection_str = inst_data.get("repository_selection", "selected").upper()
        try:
            repo_selection = RepositorySelection(repo_selection_str)
        except ValueError:
            repo_selection = RepositorySelection.SELECTED

        # Get account info
        account = inst_data.get("account", {})
        _account_login = account.get("login", "")
        _account_avatar_url = account.get("avatar_url")

        # Permissions and events
        permissions = inst_data.get("permissions", {})
        subscribed_events = inst_data.get("events", [])

        # Suspended/uninstalled
        suspended_at = inst_data.get("suspended_at")
        if suspended_at:
            suspended_at = datetime.fromisoformat(suspended_at.replace("Z", "+00:00"))
        uninstalled_at = inst_data.get("uninstalled_at")
        if uninstalled_at:
            uninstalled_at = datetime.fromisoformat(uninstalled_at.replace("Z", "+00:00"))

        if installation:
            # Update existing
            installation.target_type = target_type
            installation.repository_selection = repo_selection
            installation.permissions = permissions
            installation.subscribed_events = subscribed_events
            installation.suspended_at = suspended_at
            installation.uninstalled_at = uninstalled_at
            installation.updated_at = datetime.now(UTC)
        else:
            # Create new
            installation = GitHubInstallation(
                org_id=org.id,
                github_installation_id=github_installation_id,
                target_type=target_type,
                repository_selection=repo_selection,
                permissions=permissions,
                subscribed_events=subscribed_events,
                suspended_at=suspended_at,
                uninstalled_at=uninstalled_at,
            )
            db.add(installation)
            db.flush()

        upserted.append(installation)

    db.commit()
    for inst in upserted:
        db.refresh(inst)
    return upserted


async def _discover_and_sync_installations(
    db: Session,
    org: Organization,
) -> list[GitHubInstallation]:
    """Discover GitHub App installations and sync them to the database."""
    installations_data = await _fetch_app_installations()
    if not installations_data:
        return []

    # Filter installations that belong to this organization
    # The installation account login should match the org login (case-insensitive)
    org_login_lower = org.login.lower()
    filtered = [
        inst for inst in installations_data
        if inst.get("account", {}).get("login", "").lower() == org_login_lower
    ]

    if not filtered:
        return []

    return await _upsert_installations(db, org, filtered)


# ---- Endpoints ----

@router.get("/github/login", summary="Initiate GitHub OAuth flow")
async def github_login(
    request: Request,
    redirect_url: str | None = None,
) -> RedirectResponse:
    """Initiate GitHub OAuth flow by redirecting to GitHub."""
    settings = get_settings()

    if not settings.github_oauth_client_id:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="GitHub OAuth not configured",
        )

    # Generate state parameter
    state = _create_oauth_state()

    # Store redirect URL in state (or use a separate cookie)
    # For simplicity, we'll use a default redirect
    frontend_url = redirect_url or f"{settings.app_base_url}/dashboard"

    # Create state payload with redirect
    state_payload = {"state": state, "redirect": frontend_url}
    encoded_state = base64.urlsafe_b64encode(json.dumps(state_payload).encode()).decode().rstrip("=")

    # Build GitHub OAuth URL
    github_oauth_url = (
        "https://github.com/login/oauth/authorize"
        f"?client_id={settings.github_oauth_client_id}"
        f"&redirect_uri={settings.app_base_url}/auth/github/callback"
        "&scope=read:user,user:email,repo,admin:repo_hook"
        f"&state={encoded_state}"
    )

    # Create redirect response and set state cookie on it
    redirect_response = RedirectResponse(url=github_oauth_url, status_code=status.HTTP_302_FOUND)
    _set_oauth_state_cookie(redirect_response, encoded_state)

    return redirect_response


@router.get("/github/callback", summary="Handle GitHub OAuth callback")
async def github_callback(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),  # noqa: B008
    *,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
    error_description: str | None = None,
) -> RedirectResponse:
    """Handle GitHub OAuth callback, exchange code for token, create session."""
    settings = get_settings()

    # Handle OAuth errors
    if error:
        frontend_error_url = f"{settings.app_base_url}/login?error={error}"
        if error_description:
            frontend_error_url += f"&error_description={error_description}"
        return RedirectResponse(url=frontend_error_url, status_code=status.HTTP_302_FOUND)

    if not code:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Missing authorization code",
        )

    # Verify state
    stored_state = _get_and_clear_oauth_state(request, response)
    if not stored_state or stored_state != state:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired OAuth state",
        )

    # Decode state to get redirect URL
    try:
        padding = _BASE64_PADDING - (len(state) % _BASE64_PADDING)
        if padding != _BASE64_PADDING:
            state += "=" * padding
        state_data = json.loads(base64.urlsafe_b64decode(state.encode()))
        redirect_url = state_data.get("redirect", f"{settings.app_base_url}/dashboard")
    except Exception:
        redirect_url = f"{settings.app_base_url}/dashboard"

    # Exchange code for access token
    token_data = await _exchange_code_for_token(code)
    access_token = token_data.get("access_token")

    if not access_token:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Failed to obtain access token from GitHub",
        )

    # Fetch user info
    github_user = await _fetch_github_user(access_token)
    github_emails = await _fetch_github_user_emails(access_token)

    # Get or create user
    user = await _get_or_create_user(db, github_user, github_emails)

    # Determine organization (use user's account as org for personal accounts)
    # In a real implementation, you might let the user choose an org
    org = await _get_or_create_org(db, github_user)

    # Ensure membership
    role = OrgRole.OWNER if org.account_type == AccountType.USER else OrgRole.MEMBER
    await _ensure_membership(db, user, org, role)

    db.commit()

    # Create session
    _, session_token, csrf_token = await _create_user_session(db, user, org, request)

    # Create redirect response and set cookies on it
    redirect_response = RedirectResponse(url=redirect_url, status_code=status.HTTP_302_FOUND)
    _set_session_cookie(redirect_response, session_token, csrf_token)

    return redirect_response


@router.get("/me", response_model=AuthMeResponse, summary="Get current authenticated user")
async def auth_me(
    request: Request,
    db: Session = Depends(get_db),  # noqa: B008
    ct_session: str | None = Cookie(default=None, alias=SESSION_COOKIE_NAME),
) -> AuthMeResponse:
    """Get current authenticated user from session cookie."""
    session_data = await _get_current_session(request, db, ct_session)

    if not session_data:
        return AuthMeResponse(user=None, authenticated=False)

    _session, user, org = session_data

    # Get membership for role
    stmt = select(OrgMembership).where(
        OrgMembership.org_id == org.id, OrgMembership.user_id == user.id
    )
    membership = db.execute(stmt).scalar_one_or_none()

    auth_user = AuthUser(
        id=user.id,
        github_user_id=user.github_user_id,
        login=user.login,
        display_name=user.display_name,
        avatar_url=user.avatar_url,
        org_id=org.id,
        org_login=org.login,
        org_avatar_url=org.avatar_url,
        role=membership.role.value if membership else "MEMBER",
    )

    return AuthMeResponse(user=auth_user, authenticated=True)


@router.post("/logout", summary="Revoke session and clear cookies")
async def auth_logout(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),  # noqa: B008
    ct_session: str | None = Cookie(default=None, alias=SESSION_COOKIE_NAME),
) -> dict[str, str]:
    """Revoke current session and clear cookies."""
    if ct_session:
        payload = _verify_token(ct_session)
        if payload:
            session_id = UUID(payload.get("session_id", ""))
            stmt = select(UserSession).where(UserSession.id == session_id)
            session = db.execute(stmt).scalar_one_or_none()
            if session and session.revoked_at is None:
                session.revoked_at = datetime.now(UTC)
                db.commit()

    _clear_session_cookies(response)
    return {"status": "logged_out"}


@router.get(
    "/github/installations",
    response_model=list[GitHubInstallationResponse],
    summary="List GitHub App installations for the authenticated user",
)
async def list_github_installations(
    request: Request,
    db: Session = Depends(get_db),  # noqa: B008
    ct_session: str | None = Cookie(default=None, alias=SESSION_COOKIE_NAME),
) -> list[GitHubInstallationResponse]:
    """List GitHub App installations accessible to the authenticated user."""
    session_data = await _get_current_session(request, db, ct_session)
    if not session_data:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
        )

    _, _user, org = session_data

    # Discover and sync installations from GitHub API
    await _discover_and_sync_installations(db, org)

    # Get installations for this organization
    stmt = select(GitHubInstallation).where(
        GitHubInstallation.org_id == org.id,
        GitHubInstallation.uninstalled_at.is_(None),
    )
    installations = db.execute(stmt).scalars().all()

    return [
        GitHubInstallationResponse(
            id=inst.id,
            github_installation_id=inst.github_installation_id,
            target_type=inst.target_type.value,
            repository_selection=inst.repository_selection.value,
            account_login=org.login,
            account_avatar_url=org.avatar_url,
            suspended_at=inst.suspended_at,
        )
        for inst in installations
    ]


@router.get(
    "/github/installations/{installation_id}/repositories",
    response_model=list[RepositoryResponse],
    summary="List repositories for a GitHub App installation",
)
async def list_installation_repositories(
    installation_id: UUID,
    request: Request,
    db: Session = Depends(get_db),  # noqa: B008
    ct_session: str | None = Cookie(default=None, alias=SESSION_COOKIE_NAME),
) -> list[RepositoryResponse]:
    """List repositories for a GitHub App installation.

    Discovers and upserts repositories from GitHub API before returning them.
    Falls back to existing database records if GitHub API is unreachable.
    """
    session_data = await _get_current_session(request, db, ct_session)
    if not session_data:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
        )

    _, _user, org = session_data

    # Verify installation belongs to this org
    inst_stmt = select(GitHubInstallation).where(
        GitHubInstallation.id == installation_id,
        GitHubInstallation.org_id == org.id,
    )
    installation = db.execute(inst_stmt).scalar_one_or_none()

    if not installation:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Installation not found",
        )

    # Discover and upsert repositories from GitHub API
    repositories = await _discover_and_upsert_installation_repositories(
        db, installation, org
    )

    return [
        RepositoryResponse(
            id=repo.id,
            github_repo_id=repo.github_repo_id,
            full_name=repo.full_name,
            is_private=repo.is_private,
            default_branch=repo.default_branch,
            primary_language=repo.primary_language,
            is_enabled=repo.is_enabled,
            trust_threshold=repo.trust_threshold,
            gate_mode=repo.gate_mode.value,
        )
        for repo in repositories
    ]


@router.post(
    "/github/installations/{installation_id}/repositories/sync",
    response_model=SyncRepositoriesResponse,
    summary="Sync selected repositories to CodeTrust",
)
async def sync_installation_repositories(
    installation_id: UUID,
    request: Request,
    sync_request: SyncRepositoriesRequest,
    db: Session = Depends(get_db),  # noqa: B008
    ct_session: str | None = Cookie(default=None, alias=SESSION_COOKIE_NAME),
) -> SyncRepositoriesResponse:
    """Sync selected repositories to CodeTrust (enable them for analysis)."""
    session_data = await _get_current_session(request, db, ct_session)
    if not session_data:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
        )

    _, _user, org = session_data

    # Verify installation belongs to this org
    inst_stmt = select(GitHubInstallation).where(
        GitHubInstallation.id == installation_id,
        GitHubInstallation.org_id == org.id,
    )
    installation = db.execute(inst_stmt).scalar_one_or_none()

    if not installation:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Installation not found",
        )

    synced = 0
    skipped = 0
    synced_repos = []

    for repo_id in sync_request.repository_ids:
        repo_stmt = select(Repository).where(
            Repository.id == repo_id,
            Repository.installation_id == installation_id,
        )
        repo = db.execute(repo_stmt).scalar_one_or_none()

        if not repo:
            skipped += 1
            continue

        if repo.is_enabled:
            skipped += 1
            continue

        # Enable the repository
        repo.is_enabled = True
        repo.removed_at = None
        repo.updated_at = datetime.now(UTC)
        synced += 1
        synced_repos.append(
            RepositoryResponse(
                id=repo.id,
                github_repo_id=repo.github_repo_id,
                full_name=repo.full_name,
                is_private=repo.is_private,
                default_branch=repo.default_branch,
                primary_language=repo.primary_language,
                is_enabled=repo.is_enabled,
                trust_threshold=repo.trust_threshold,
                gate_mode=repo.gate_mode.value,
            )
        )

    db.commit()

    return SyncRepositoriesResponse(
        synced=synced,
        skipped=skipped,
        repositories=synced_repos,
    )