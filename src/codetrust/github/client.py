"""GitHub App client with JWT authentication and Check Run lifecycle management."""

from __future__ import annotations

import asyncio
import time
from contextlib import suppress
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, cast

import httpx
import jwt
from pydantic import BaseModel, Field

from codetrust.config import get_settings

HTTP_UNAUTHORIZED = 401


@dataclass
class InstallationToken:
    """Cached installation access token with expiry tracking."""

    token: str
    expires_at: datetime
    installation_id: int

    def is_expired(self, buffer_seconds: int = 60) -> bool:
        """Check if token is expired or near expiry."""
        return datetime.now(UTC) >= (self.expires_at - timedelta(seconds=buffer_seconds))


class CheckRunOutput(BaseModel):
    """GitHub Check Run output structure."""

    title: str = Field(..., max_length=255)
    summary: str = Field(..., max_length=65535)
    text: str | None = Field(default=None, max_length=65535)
    annotations: list[dict[str, Any]] = Field(default_factory=list)
    images: list[dict[str, Any]] = Field(default_factory=list)


class CheckRunCreate(BaseModel):
    """Request body for creating a check run."""

    name: str = "CodeTrust Analysis"
    head_sha: str
    status: str = "queued"  # queued, in_progress, completed
    started_at: datetime | None = None
    conclusion: str | None = None  # success, failure, neutral, cancelled, timed_out, action_required
    completed_at: datetime | None = None
    output: CheckRunOutput | None = None
    actions: list[dict[str, Any]] = Field(default_factory=list)


class CheckRunUpdate(BaseModel):
    """Request body for updating a check run."""

    name: str | None = None
    status: str | None = None
    conclusion: str | None = None
    completed_at: datetime | None = None
    output: CheckRunOutput | None = None
    actions: list[dict[str, Any]] = Field(default_factory=list)


class GitHubAppClient:
    """GitHub App client with JWT auth and installation token caching."""

    GITHUB_API_URL = "https://api.github.com"
    JWT_TTL_SECONDS = 480  # 8 minutes (exp - iat = 480 + 60 = 540s, strictly under GitHub's 600s max)
    TOKEN_CACHE_TTL_SECONDS = 300  # 5 minutes buffer before 1-hour token expiry

    def __init__(
        self,
        app_id: int | None = None,
        private_key: str | None = None,
        http_client: httpx.AsyncClient | None = None,
    ):
        settings = get_settings()
        self.app_id = app_id or settings.github_app_id
        self.private_key = private_key or (
            settings.github_app_private_key.get_secret_value() if settings.github_app_private_key else None
        )
        self._http_client = http_client
        self._token_cache: dict[int, InstallationToken] = {}
        self._jwt_cache: tuple[str, float] | None = None  # (jwt, expires_at_timestamp)

        if not self.app_id or not self.private_key:
            raise ValueError("GitHub App ID and private key are required")

    @property
    def http_client(self) -> httpx.AsyncClient:
        """Get or create the HTTP client."""
        if self._http_client is None:
            self._http_client = httpx.AsyncClient(
                base_url=self.GITHUB_API_URL,
                timeout=httpx.Timeout(30.0, connect=10.0),
                headers={
                    "Accept": "application/vnd.github+json",
                    "X-GitHub-Api-Version": "2022-11-28",
                },
            )
        return self._http_client

    async def close(self) -> None:
        """Close the HTTP client."""
        if self._http_client:
            await self._http_client.aclose()
            self._http_client = None

    def _generate_jwt(self) -> str:
        """Generate a JWT for GitHub App authentication."""
        now = int(time.time())
        payload = {
            "iat": now - 60,  # Issued 60 seconds ago to account for clock skew
            "exp": now + self.JWT_TTL_SECONDS,
            "iss": str(self.app_id),
        }
        private_key: str = self.private_key or ""
        return jwt.encode(payload, private_key, algorithm="RS256")

    def _get_jwt(self) -> str:
        """Get cached JWT or generate new one."""
        now = time.time()
        if self._jwt_cache and self._jwt_cache[1] > now + 60:  # 60s buffer
            return self._jwt_cache[0]

        jwt_token = self._generate_jwt()
        self._jwt_cache = (jwt_token, now + self.JWT_TTL_SECONDS)
        return jwt_token

    async def _get_installation_token(self, installation_id: int) -> InstallationToken:
        """Get installation access token, using cache if valid."""
        # Check cache
        cached = self._token_cache.get(installation_id)
        if cached and not cached.is_expired():
            return cached

        # Fetch new token
        jwt_token = self._get_jwt()
        response = await self.http_client.post(
            f"/app/installations/{installation_id}/access_tokens",
            headers={"Authorization": f"Bearer {jwt_token}"},
        )
        response.raise_for_status()
        data = response.json()

        token = InstallationToken(
            token=data["token"],
            expires_at=datetime.fromisoformat(data["expires_at"].replace("Z", "+00:00")),
            installation_id=installation_id,
        )
        self._token_cache[installation_id] = token
        return token

    async def _request_with_retry(
        self,
        method: str,
        path: str,
        installation_id: int,
        **kwargs: Any,
    ) -> httpx.Response:
        """Make authenticated request with automatic token refresh and retry on 429/5xx."""
        max_retries = 3
        base_delay = 1.0

        for attempt in range(max_retries):
            token = await self._get_installation_token(installation_id)

            headers = kwargs.pop("headers", {})
            headers["Authorization"] = f"Bearer {token.token}"

            response = await self.http_client.request(
                method,
                path,
                headers=headers,
                **kwargs,
            )

            if response.status_code == HTTP_UNAUTHORIZED:
                # Token might be invalid, clear cache and retry
                self._token_cache.pop(installation_id, None)
                if attempt < max_retries - 1:
                    continue
                response.raise_for_status()

            if response.status_code in (429, 500, 502, 503, 504) and attempt < max_retries - 1:
                # Retry with exponential backoff
                delay = base_delay * (2**attempt)
                # Respect Retry-After header if present
                retry_after = response.headers.get("Retry-After")
                if retry_after:
                    with suppress(ValueError):
                        delay = max(delay, float(retry_after))
                await asyncio.sleep(delay)
                continue

            response.raise_for_status()
            return response

        # If we got here, all retries failed
        # This should never be reached due to raise_for_status above
        raise RuntimeError("All retries exhausted")

    # ---- Check Run Lifecycle Methods ----

    async def create_check_run(
        self,
        *,
        installation_id: int,
        owner: str,
        repo: str,
        head_sha: str,
        name: str = "CodeTrust Analysis",
        initial_status: str = "queued",
    ) -> dict[str, Any]:
        """Create a new check run."""
        payload = CheckRunCreate(
            name=name,
            head_sha=head_sha,
            status=initial_status,
            started_at=datetime.now(UTC) if initial_status == "in_progress" else None,
        ).model_dump(exclude_none=True)

        response = await self._request_with_retry(
            "POST",
            f"/repos/{owner}/{repo}/check-runs",
            installation_id,
            json=payload,
        )
        return cast("dict[str, Any]", response.json())

    async def update_check_run(
        self,
        *,
        installation_id: int,
        owner: str,
        repo: str,
        check_run_id: int,
        update: CheckRunUpdate,
    ) -> dict[str, Any]:
        """Update an existing check run."""
        payload = update.model_dump(exclude_none=True)

        response = await self._request_with_retry(
            "PATCH",
            f"/repos/{owner}/{repo}/check-runs/{check_run_id}",
            installation_id,
            json=payload,
        )
        return cast("dict[str, Any]", response.json())

    async def get_check_run(
        self,
        *,
        installation_id: int,
        owner: str,
        repo: str,
        check_run_id: int,
    ) -> dict[str, Any]:
        """Get a check run by ID."""
        response = await self._request_with_retry(
            "GET",
            f"/repos/{owner}/{repo}/check-runs/{check_run_id}",
            installation_id,
        )
        return cast("dict[str, Any]", response.json())

    # ---- High-level Check Run State Transitions ----

    async def set_queued(
        self,
        installation_id: int,
        owner: str,
        repo: str,
        head_sha: str,
        name: str = "CodeTrust Analysis",
    ) -> int:
        """Create check run in queued state, return check_run_id."""
        result = await self.create_check_run(
            installation_id=installation_id,
            owner=owner,
            repo=repo,
            head_sha=head_sha,
            name=name,
            initial_status="queued",
        )
        return cast(int, result["id"])

    async def set_in_progress(
        self,
        installation_id: int,
        owner: str,
        repo: str,
        check_run_id: int,
        output: CheckRunOutput | None = None,
    ) -> None:
        """Update check run to in_progress."""
        await self.update_check_run(
            installation_id=installation_id,
            owner=owner,
            repo=repo,
            check_run_id=check_run_id,
            update=CheckRunUpdate(
                status="in_progress",
                started_at=datetime.now(UTC),
                output=output,
            ),
        )

    async def set_completed(
        self,
        *,
        installation_id: int,
        owner: str,
        repo: str,
        check_run_id: int,
        conclusion: str,
        output: CheckRunOutput,
    ) -> None:
        """Update check run to completed with conclusion."""
        await self.update_check_run(
            installation_id=installation_id,
            owner=owner,
            repo=repo,
            check_run_id=check_run_id,
            update=CheckRunUpdate(
                status="completed",
                conclusion=conclusion,
                completed_at=datetime.now(UTC),
                output=output,
            ),
        )

    async def set_failed(
        self,
        *,
        installation_id: int,
        owner: str,
        repo: str,
        check_run_id: int,
        error_message: str,
        output: CheckRunOutput | None = None,
    ) -> None:
        """Update check run to completed with failure conclusion."""
        if output is None:
            output = CheckRunOutput(
                title="Analysis Failed",
                summary=error_message[:65535],
            )
        await self.set_completed(
            installation_id=installation_id,
            owner=owner,
            repo=repo,
            check_run_id=check_run_id,
            conclusion="failure",
            output=output,
        )

    async def set_timed_out(
        self,
        installation_id: int,
        owner: str,
        repo: str,
        check_run_id: int,
        output: CheckRunOutput | None = None,
    ) -> None:
        """Update check run to completed with timed_out conclusion."""
        if output is None:
            output = CheckRunOutput(
                title="Analysis Timed Out",
                summary="The analysis exceeded the maximum allowed runtime and was terminated.",
            )
        await self.set_completed(
            installation_id=installation_id,
            owner=owner,
            repo=repo,
            check_run_id=check_run_id,
            conclusion="timed_out",
            output=output,
        )

    # ---- Annotation Batching (GitHub limits to 50 per request) ----

    @staticmethod
    def batch_annotations(
        annotations: list[dict[str, Any]], batch_size: int = 50
    ) -> list[list[dict[str, Any]]]:
        """Split annotations into batches of max batch_size."""
        return [annotations[i : i + batch_size] for i in range(0, len(annotations), batch_size)]

    async def update_check_run_with_annotations(
        self,
        *,
        installation_id: int,
        owner: str,
        repo: str,
        check_run_id: int,
        conclusion: str,
        title: str,
        summary: str,
        annotations: list[dict[str, Any]],
        text: str | None = None,
    ) -> None:
        """
        Update check run with conclusion and annotations, handling batching.

        GitHub limits annotations to 50 per request. This method sends the first
        batch with the initial update, then additional batches via subsequent updates.
        """
        batches = self.batch_annotations(annotations)

        if not batches:
            # No annotations, single update
            await self.set_completed(
                installation_id=installation_id,
                owner=owner,
                repo=repo,
                check_run_id=check_run_id,
                conclusion=conclusion,
                output=CheckRunOutput(title=title, summary=summary, text=text),
            )
            return

        # First batch with initial completion
        await self.update_check_run(
            installation_id=installation_id,
            owner=owner,
            repo=repo,
            check_run_id=check_run_id,
            update=CheckRunUpdate(
                status="completed",
                conclusion=conclusion,
                completed_at=datetime.now(UTC),
                output=CheckRunOutput(
                    title=title,
                    summary=summary,
                    text=text,
                    annotations=batches[0],
                ),
            ),
        )

        # Additional batches
        for batch in batches[1:]:
            await self.update_check_run(
                installation_id=installation_id,
                owner=owner,
                repo=repo,
                check_run_id=check_run_id,
                update=CheckRunUpdate(
                    output=CheckRunOutput(
                        title=title,
                        summary=summary,
                        annotations=batch,
                    ),
                ),
            )


# Singleton instance for convenience
class _ClientHolder:
    """Holder for singleton GitHubAppClient to avoid global statement."""

    instance: GitHubAppClient | None = None


def get_github_client() -> GitHubAppClient:
    """Get or create the singleton GitHubAppClient."""
    if _ClientHolder.instance is None:
        _ClientHolder.instance = GitHubAppClient()
    return _ClientHolder.instance


async def close_github_client() -> None:
    """Close the singleton GitHubAppClient."""
    if _ClientHolder.instance:
        await _ClientHolder.instance.close()
        _ClientHolder.instance = None
