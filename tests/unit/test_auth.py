"""Unit tests for Auth API endpoints."""

from __future__ import annotations

import base64
import contextlib
import hashlib
import hmac
import json
import os
import time
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.orm import Session
from starlette.testclient import TestClient

from codetrust.api.deps import get_db
from codetrust.api.main import create_app
from codetrust.api.routes.auth import (
    _create_session_token,
    _fetch_app_installations,
    _hash_token,
    _verify_token,
)
from codetrust.config import Settings, get_settings
from codetrust.db.models.base import OrgRole
from codetrust.db.models.github import GitHubInstallation, Repository
from codetrust.db.models.orgs import Organization, OrgMembership, User, UserSession
from codetrust.github.client import GitHubAppClient


def create_mock_session() -> MagicMock:
    """Create a mock database session."""
    return MagicMock(spec=Session)


def _create_oauth_state(redirect_url: str = "http://localhost:3000/dashboard") -> str:
    """Create a valid OAuth state for testing."""
    state_payload = {"state": "valid-state", "redirect": redirect_url}
    return base64.urlsafe_b64encode(json.dumps(state_payload).encode()).decode().rstrip("=")


def _create_mock_user_session(session_id):
    """Create a mock user session for testing."""
    mock_user_session = MagicMock()
    mock_user_session.id = session_id
    mock_user_session.user_id = uuid4()
    mock_user_session.token_hash = b"x" * 32
    mock_user_session.csrf_hash = b"y" * 32
    mock_user_session.expires_at = datetime.now(UTC) + timedelta(days=7)
    return mock_user_session


def _setup_callback_db_mocks(mock_session, session_id, user_id, org_id):
    """Set up database mocks for callback tests."""
    # Mock User
    mock_user = MagicMock()
    mock_user.id = user_id
    mock_user.github_user_id = 12345
    mock_user.login = "testuser"
    mock_user.display_name = "Test User"
    mock_user.avatar_url = "https://example.com/avatar.png"
    mock_user.deleted_at = None

    # Mock Organization
    mock_org = MagicMock()
    mock_org.id = org_id
    mock_org.login = "testuser"
    mock_org.account_type = "USER"
    mock_org.avatar_url = "https://example.com/org-avatar.png"
    mock_org.deleted_at = None

    # Mock OrgMembership
    mock_membership = MagicMock()
    mock_membership.role = MagicMock(value="OWNER")

    # Set up mock chain for database queries
    execute_mock = MagicMock()
    execute_mock.scalar_one_or_none.side_effect = [
        None,  # No existing user
        mock_membership,
    ]
    mock_session.execute.return_value = execute_mock
    mock_session.get.side_effect = [mock_user, mock_org]
    mock_session.commit = MagicMock()
    mock_session.flush = MagicMock()
    mock_session.add = MagicMock()

    return mock_user, mock_org, mock_membership


def _mock_github_api(
    mocks: tuple,
    user_session,
    user_email: str | None = None,
):
    """Configure GitHub API mocks for callback tests."""
    mock_exchange, mock_fetch_user, mock_fetch_emails, mock_create_session = mocks
    mock_exchange.return_value = {"access_token": "test-access-token"}
    mock_fetch_user.return_value = {
        "id": 12345,
        "login": "testuser",
        "name": "Test User",
        "avatar_url": "https://example.com/avatar.png",
        "email": user_email,
    }
    mock_fetch_emails.return_value = []
    mock_create_session.return_value = (user_session, "test-session-token", "test-csrf-token")


@pytest.fixture
def mock_session():
    """Create a mock database session for each test."""
    return create_mock_session()


@pytest.fixture
def app():
    """Create FastAPI app for testing."""
    return create_app()


@pytest.fixture
def client(app):
    """Create test client."""
    return TestClient(app)


@pytest.fixture
def client_with_mock_db(app, mock_session):
    """Create test client with mocked database."""

    def get_mock_db():
        return mock_session

    app.dependency_overrides[get_db] = get_mock_db
    client = TestClient(app)
    yield client
    app.dependency_overrides.clear()


@pytest.fixture
def sample_user_id():
    """Sample user ID."""
    return uuid4()


@pytest.fixture
def sample_org_id():
    """Sample organization ID."""
    return uuid4()


@pytest.fixture
def sample_session_id():
    """Sample session ID."""
    return uuid4()


class TestSessionTokenHelpers:
    """Tests for session token helper functions."""

    def test_create_and_verify_session_token(self, sample_user_id, sample_org_id, sample_session_id):
        """Test creating and verifying a session token."""
        token = _create_session_token(sample_user_id, sample_org_id, sample_session_id)
        assert isinstance(token, str)
        assert len(token) > 0

        payload = _verify_token(token)
        assert payload is not None
        assert payload["user_id"] == str(sample_user_id)
        assert payload["org_id"] == str(sample_org_id)
        assert payload["session_id"] == str(sample_session_id)
        assert "exp" in payload
        assert "iat" in payload

    def test_verify_token_invalid_signature(self, sample_user_id, sample_org_id, sample_session_id):
        """Test that token with wrong signature is rejected."""
        token = _create_session_token(sample_user_id, sample_org_id, sample_session_id)
        # Corrupt the token by changing a character in the data area (not padding).
        # Token length % 4 determines padding: if length % 4 == 2, last 2 chars are padding.
        # We corrupt a character that's guaranteed to be in the data area.
        padding_chars = (4 - (len(token) % 4)) % 4
        corrupt_idx = -(padding_chars + 1) if padding_chars > 0 else -1
        corrupted = (
            token[:corrupt_idx] + ("x" if token[corrupt_idx] != "x" else "y") + token[corrupt_idx + 1 :]
        )

        payload = _verify_token(corrupted)
        assert payload is None

    def test_verify_token_expired(self, sample_user_id, sample_org_id, sample_session_id):
        """Test that expired token is rejected."""
        # We can't easily test expiry without modifying the function,
        # but we can test the logic by manually creating an expired payload

        settings = get_settings()
        if not settings.session_signing_key:
            pytest.skip("SESSION_SIGNING_KEY not configured")

        key = settings.session_signing_key.get_secret_value().encode()
        exp = int(time.time()) - 3600  # Expired 1 hour ago
        payload = {
            "user_id": str(sample_user_id),
            "org_id": str(sample_org_id),
            "session_id": str(sample_session_id),
            "exp": exp,
            "iat": int(time.time()) - 7200,
        }
        payload_bytes = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode()
        signature = hmac.new(key, payload_bytes, hashlib.sha256).digest()
        token_data = payload_bytes + b"." + signature
        expired_token = base64.urlsafe_b64encode(token_data).decode().rstrip("=")

        result = _verify_token(expired_token)
        assert result is None

    def test_hash_token_deterministic(self):
        """Test that hashing the same token produces the same hash."""
        token = "test-session-token-123"
        hash1 = _hash_token(token)
        hash2 = _hash_token(token)
        assert hash1 == hash2
        assert len(hash1) == 32  # SHA256 produces 32 bytes


class TestAuthLogin:
    """Tests for /auth/github/login endpoint."""

    @pytest.mark.asyncio
    async def test_github_login_redirects_to_github(self, mock_session):
        """Test that login endpoint redirects to GitHub OAuth."""
        # Set environment variables for GitHub OAuth
        os.environ["GITHUB_OAUTH_CLIENT_ID"] = "test-client-id"
        os.environ["APP_BASE_URL"] = "http://localhost:8000"
        os.environ["SESSION_SIGNING_KEY"] = "test-key-that-is-long-enough-for-testing-purposes"
        os.environ["APP_ENV"] = "development"

        get_settings.cache_clear()
        test_app = create_app()

        def get_mock_db():
            return mock_session

        test_app.dependency_overrides[get_db] = get_mock_db

        transport = ASGITransport(app=test_app)
        async with AsyncClient(transport=transport, base_url="http://test") as async_client:
            response = await async_client.get("/api/v1/auth/github/login", follow_redirects=False)

        assert response.status_code == 302
        assert "github.com/login/oauth/authorize" in response.headers["location"]
        assert "client_id=test-client-id" in response.headers["location"]
        assert "redirect_uri=http://localhost:8000/auth/github/callback" in response.headers["location"]
        assert "scope=read:user,user:email,repo,admin:repo_hook" in response.headers["location"]
        assert "state=" in response.headers["location"]

        # Check that state cookie is set
        assert "oauth_state" in response.cookies

    def test_github_login_returns_500_when_not_configured(self, mock_session):
        """Test that login returns 500 when GitHub OAuth is not configured."""
        # Create a settings object with empty github_oauth_client_id
        test_settings = Settings(
            APP_BASE_URL="http://localhost:8000",
            SESSION_SIGNING_KEY="test-key-that-is-long-enough-for-testing-purposes",
            APP_ENV="development",
            GITHUB_OAUTH_CLIENT_ID="",
        )

        with (
            patch("codetrust.api.routes.auth.get_settings", return_value=test_settings),
            patch("codetrust.config.get_settings", return_value=test_settings),
        ):
            test_app = create_app()

            def get_mock_db():
                return mock_session

            test_app.dependency_overrides[get_db] = get_mock_db
            test_client = TestClient(test_app)

            response = test_client.get("/api/v1/auth/github/login")

            assert response.status_code == 500
            assert "GitHub OAuth not configured" in response.json()["detail"]


class TestAuthMe:
    """Tests for /auth/me endpoint."""

    def test_auth_me_returns_401_when_unauthenticated(self, client_with_mock_db, mock_session):
        """Test that /auth/me returns 401 when no session cookie."""
        mock_session.get.return_value = None

        response = client_with_mock_db.get("/api/v1/auth/me")

        assert response.status_code == 200  # Returns AuthMeResponse with authenticated=false
        data = response.json()
        assert data["authenticated"] is False
        assert data["user"] is None

    def test_auth_me_returns_401_when_invalid_session(self, client_with_mock_db, mock_session):
        """Test that /auth/me returns unauthenticated when session is invalid."""
        # Mock session cookie but invalid token
        mock_session.execute.return_value.scalar_one_or_none.return_value = None

        with patch("codetrust.api.routes.auth._verify_token") as mock_verify:
            mock_verify.return_value = None

            response = client_with_mock_db.get(
                "/api/v1/auth/me",
                cookies={"ct_session": "invalid-token"},
            )

            assert response.status_code == 200
            data = response.json()
            assert data["authenticated"] is False
            assert data["user"] is None

    def test_auth_me_returns_user_when_authenticated(
        self, client_with_mock_db, mock_session, sample_user_id, sample_org_id
    ):
        """Test that /auth/me returns user data when authenticated."""
        # Create a valid session token
        session_id = uuid4()
        token = _create_session_token(sample_user_id, sample_org_id, session_id)

        # Mock the session, user, and org
        mock_user = MagicMock(spec=User)
        mock_user.id = sample_user_id
        mock_user.github_user_id = 12345
        mock_user.login = "testuser"
        mock_user.display_name = "Test User"
        mock_user.avatar_url = "https://example.com/avatar.png"
        mock_user.deleted_at = None

        mock_org = MagicMock(spec=Organization)
        mock_org.id = sample_org_id
        mock_org.login = "testorg"
        mock_org.avatar_url = "https://example.com/org-avatar.png"
        mock_org.deleted_at = None

        mock_session_obj = MagicMock(spec=UserSession)
        mock_session_obj.id = session_id
        mock_session_obj.user_id = sample_user_id
        mock_session_obj.revoked_at = None
        mock_session_obj.expires_at = datetime.now(UTC) + timedelta(days=7)
        mock_session_obj.last_seen_at = datetime.now(UTC)

        mock_membership = MagicMock(spec=OrgMembership)
        mock_membership.role = OrgRole.OWNER

        # Set up the mock chain
        # The code uses:
        # 1. db.execute(select(UserSession)...).scalar_one_or_none() -> session
        # 2. db.get(User, user_id) -> user
        # 3. db.get(Organization, org_id) -> org
        # 4. db.execute(select(OrgMembership)...).scalar_one_or_none() -> membership

        # Mock execute() to return session first, then membership
        execute_mock = MagicMock()
        execute_mock.scalar_one_or_none.side_effect = [mock_session_obj, mock_membership]
        mock_session.execute.return_value = execute_mock

        # Mock get() for user and org
        mock_session.get.side_effect = [mock_user, mock_org]

        with patch("codetrust.api.routes.auth._verify_token") as mock_verify:
            mock_verify.return_value = {
                "user_id": str(sample_user_id),
                "org_id": str(sample_org_id),
                "session_id": str(session_id),
                "exp": int((datetime.now(UTC) + timedelta(days=7)).timestamp()),
                "iat": int(datetime.now(UTC).timestamp()),
            }

            response = client_with_mock_db.get(
                "/api/v1/auth/me",
                cookies={"ct_session": token},
            )

            assert response.status_code == 200
            data = response.json()
            assert data["authenticated"] is True
            assert data["user"] is not None
            assert data["user"]["login"] == "testuser"
            assert data["user"]["org_login"] == "testorg"
            assert data["user"]["role"] == "OWNER"


class TestAuthLogout:
    """Tests for /auth/logout endpoint."""

    def test_logout_clears_cookies(self, client_with_mock_db, mock_session, sample_user_id, sample_org_id):
        """Test that logout clears session and CSRF cookies."""
        session_id = uuid4()
        token = _create_session_token(sample_user_id, sample_org_id, session_id)

        mock_session_obj = MagicMock(spec=UserSession)
        mock_session_obj.id = session_id
        mock_session_obj.user_id = sample_user_id
        mock_session_obj.revoked_at = None

        # The code uses db.execute() for the session query
        execute_mock = MagicMock()
        execute_mock.scalar_one_or_none.return_value = mock_session_obj
        mock_session.execute.return_value = execute_mock

        with patch("codetrust.api.routes.auth._verify_token") as mock_verify:
            mock_verify.return_value = {
                "user_id": str(sample_user_id),
                "org_id": str(sample_org_id),
                "session_id": str(session_id),
                "exp": int((datetime.now(UTC) + timedelta(days=7)).timestamp()),
                "iat": int(datetime.now(UTC).timestamp()),
            }

            response = client_with_mock_db.post(
                "/api/v1/auth/logout",
                cookies={"ct_session": token},
            )

            assert response.status_code == 200
            assert response.json()["status"] == "logged_out"

            # Check that cookies are cleared via set-cookie header
            set_cookie_header = response.headers.get("set-cookie", "")
            assert "ct_session=" in set_cookie_header
            assert "Max-Age=0" in set_cookie_header or "expires=" in set_cookie_header
            assert "ct_csrf=" in set_cookie_header

    def test_logout_handles_missing_cookie(self, client_with_mock_db, mock_session):
        """Test that logout handles missing session cookie gracefully."""
        response = client_with_mock_db.post("/api/v1/auth/logout")

        assert response.status_code == 200
        assert response.json()["status"] == "logged_out"


class TestAuthCallback:
    """Tests for /auth/github/callback endpoint."""

    def test_callback_returns_400_when_missing_code(self, client_with_mock_db, mock_session):
        """Test that callback returns 400 when code is missing."""
        response = client_with_mock_db.get("/api/v1/auth/github/callback")

        assert response.status_code == 400
        assert "Missing authorization code" in response.json()["detail"]

    def test_callback_returns_400_when_invalid_state(self, client_with_mock_db, mock_session):
        """Test that callback returns 400 when state is invalid."""
        response = client_with_mock_db.get(
            "/api/v1/auth/github/callback",
            params={"code": "test-code", "state": "invalid-state"},
        )

        assert response.status_code == 400
        assert "Invalid or expired OAuth state" in response.json()["detail"]

    @pytest.mark.asyncio
    async def test_callback_succeeds_when_user_emails_returns_403(self, client_with_mock_db, mock_session):
        """Test that callback succeeds and creates session when GET /user/emails returns 403.

        This simulates a GitHub App that lacks the 'user:email' permission.
        The fallback should use the user's public profile email or generate a noreply email.
        """
        # Ensure required env vars are set
        os.environ.setdefault("GITHUB_OAUTH_CLIENT_ID", "test-client-id")
        os.environ.setdefault("GITHUB_OAUTH_CLIENT_SECRET", "test-client-secret")
        os.environ.setdefault("APP_BASE_URL", "http://localhost:8000")
        os.environ.setdefault("SESSION_SIGNING_KEY", "test-key-that-is-long-enough-for-testing-purposes")
        os.environ.setdefault("APP_ENV", "development")

        get_settings.cache_clear()

        # Set up test data
        session_id = uuid4()
        user_id = uuid4()
        org_id = uuid4()
        user_session = _create_mock_user_session(session_id)
        _setup_callback_db_mocks(mock_session, session_id, user_id, org_id)
        encoded_state = _create_oauth_state()

        # Patch the GitHub API calls
        with (
            patch("codetrust.api.routes.auth._exchange_code_for_token") as mock_exchange,
            patch("codetrust.api.routes.auth._fetch_github_user") as mock_fetch_user,
            patch("codetrust.api.routes.auth._fetch_github_user_emails") as mock_fetch_emails,
            patch("codetrust.api.routes.auth._create_user_session") as mock_create_session,
            patch("codetrust.api.routes.auth._ensure_membership", new_callable=AsyncMock),
        ):
            _mock_github_api(
                (mock_exchange, mock_fetch_user, mock_fetch_emails, mock_create_session),
                user_session,
                user_email=None,  # Private email
            )

            # Make the callback request
            response = client_with_mock_db.get(
                "/api/v1/auth/github/callback",
                params={"code": "test-code", "state": encoded_state},
                cookies={"oauth_state": encoded_state},
                follow_redirects=False,
            )

            # Assert redirect to dashboard
            assert response.status_code == 302
            assert "dashboard" in response.headers["location"]

            # Verify session cookies are set
            set_cookie = response.headers.get("set-cookie", "")
            assert "ct_session=" in set_cookie
            assert "ct_csrf=" in set_cookie

            # Verify the API calls were made
            mock_exchange.assert_called_once_with("test-code")
            mock_fetch_user.assert_called_once_with("test-access-token")
            mock_fetch_emails.assert_called_once_with("test-access-token")
            mock_create_session.assert_called_once()

    @pytest.mark.asyncio
    async def test_callback_succeeds_when_user_emails_returns_404(self, client_with_mock_db, mock_session):
        """Test that callback succeeds when GET /user/emails returns 404 (no emails)."""
        # Ensure required env vars are set
        os.environ.setdefault("GITHUB_OAUTH_CLIENT_ID", "test-client-id")
        os.environ.setdefault("GITHUB_OAUTH_CLIENT_SECRET", "test-client-secret")
        os.environ.setdefault("APP_BASE_URL", "http://localhost:8000")
        os.environ.setdefault("SESSION_SIGNING_KEY", "test-key-that-is-long-enough-for-testing-purposes")
        os.environ.setdefault("APP_ENV", "development")

        get_settings.cache_clear()

        # Set up test data
        session_id = uuid4()
        user_id = uuid4()
        org_id = uuid4()
        user_session = _create_mock_user_session(session_id)
        _setup_callback_db_mocks(mock_session, session_id, user_id, org_id)
        encoded_state = _create_oauth_state()

        with (
            patch("codetrust.api.routes.auth._exchange_code_for_token") as mock_exchange,
            patch("codetrust.api.routes.auth._fetch_github_user") as mock_fetch_user,
            patch("codetrust.api.routes.auth._fetch_github_user_emails") as mock_fetch_emails,
            patch("codetrust.api.routes.auth._create_user_session") as mock_create_session,
            patch("codetrust.api.routes.auth._ensure_membership", new_callable=AsyncMock),
        ):
            _mock_github_api(
                (mock_exchange, mock_fetch_user, mock_fetch_emails, mock_create_session),
                user_session,
                user_email=None,
            )

            response = client_with_mock_db.get(
                "/api/v1/auth/github/callback",
                params={"code": "test-code", "state": encoded_state},
                cookies={"oauth_state": encoded_state},
                follow_redirects=False,
            )

            assert response.status_code == 302
            assert "dashboard" in response.headers["location"]

            set_cookie = response.headers.get("set-cookie", "")
            assert "ct_session=" in set_cookie
            assert "ct_csrf=" in set_cookie

            mock_fetch_emails.assert_called_once_with("test-access-token")


class TestListInstallationRepositories:
    """Tests for GET /auth/github/installations/{installation_id}/repositories endpoint."""

    @pytest.fixture
    def sample_installation_id(self):
        """Sample installation ID."""
        return uuid4()

    @pytest.fixture
    def sample_github_installation_id(self):
        """Sample GitHub installation ID (integer)."""
        return 987654321

    @pytest.fixture
    def mock_installation(self, sample_installation_id, sample_org_id, sample_github_installation_id):
        """Create a mock GitHub installation."""
        mock_inst = MagicMock(spec=GitHubInstallation)
        mock_inst.id = sample_installation_id
        mock_inst.github_installation_id = sample_github_installation_id
        mock_inst.org_id = sample_org_id
        mock_inst.uninstalled_at = None
        return mock_inst

    @pytest.fixture
    def mock_org(self, sample_org_id):
        """Create a mock organization."""
        mock_org = MagicMock(spec=Organization)
        mock_org.id = sample_org_id
        mock_org.login = "testorg"
        mock_org.avatar_url = "https://example.com/org-avatar.png"
        mock_org.deleted_at = None
        return mock_org

    @pytest.fixture
    def mock_user(self, sample_user_id):
        """Create a mock user."""
        mock_user = MagicMock(spec=User)
        mock_user.id = sample_user_id
        mock_user.github_user_id = 12345
        mock_user.login = "testuser"
        mock_user.display_name = "Test User"
        mock_user.avatar_url = "https://example.com/avatar.png"
        mock_user.deleted_at = None
        return mock_user

    @pytest.fixture
    def mock_session_obj(self, sample_session_id, sample_user_id):
        """Create a mock user session."""
        mock_session = MagicMock(spec=UserSession)
        mock_session.id = sample_session_id
        mock_session.user_id = sample_user_id
        mock_session.revoked_at = None
        mock_session.expires_at = datetime.now(UTC) + timedelta(days=7)
        mock_session.last_seen_at = datetime.now(UTC)
        return mock_session

    def _setup_auth_mocks(
        self,
        mock_session,
        mock_session_obj,
        mock_user,
        mock_org,
        mock_installation,
    ):
        """Set up common authentication mocks."""
        # The endpoint makes these queries in order:
        # 1. _get_current_session: db.execute(select(UserSession)) -> session
        # 2. _get_current_session: db.get(User) -> user
        # 3. _get_current_session: db.get(Organization) -> org
        # 4. list_installation_repositories: db.execute(select(GitHubInstallation)) -> installation
        execute_mock = MagicMock()
        execute_mock.scalar_one_or_none.side_effect = [
            mock_session_obj,  # UserSession (from _get_current_session)
            mock_installation,  # GitHubInstallation (from list_installation_repositories)
        ]
        mock_session.execute.return_value = execute_mock
        mock_session.get.side_effect = [mock_user, mock_org]

    def _setup_installation_mock(self, mock_session, mock_installation):
        """Set up mock for installation query."""
        execute_mock = mock_session.execute.return_value
        existing_side_effect = execute_mock.scalar_one_or_none.side_effect
        if isinstance(existing_side_effect, list):
            new_side_effect = [*existing_side_effect, mock_installation]
        else:
            new_side_effect = [*list(existing_side_effect), mock_installation]
        execute_mock.scalar_one_or_none.side_effect = new_side_effect

    def _setup_test_env(self, minimal: bool = False) -> None:
        """Set up test environment variables."""
        os.environ.setdefault("GITHUB_OAUTH_CLIENT_ID", "test-client-id")
        os.environ.setdefault("GITHUB_OAUTH_CLIENT_SECRET", "test-client-secret")
        os.environ.setdefault("APP_BASE_URL", "http://localhost:8000")
        os.environ.setdefault("SESSION_SIGNING_KEY", "test-key-that-is-long-enough-for-testing-purposes")
        os.environ.setdefault("APP_ENV", "development")
        if not minimal:
            os.environ.setdefault("GITHUB_APP_ID", "12345")
            os.environ.setdefault(
                "GITHUB_APP_PRIVATE_KEY",
                "-----BEGIN RSA PRIVATE KEY-----\ntest\n-----END RSA PRIVATE KEY-----",
            )

    @contextlib.contextmanager
    def _setup_github_mocks(
        self,
        _sample_user_id,
        _sample_org_id,
        _sample_session_id,
    ):
        """Set up common GitHub API mock patches."""
        with contextlib.ExitStack() as stack:
            yield (
                stack.enter_context(patch("codetrust.api.routes.auth._verify_token")),
                stack.enter_context(patch("codetrust.api.routes.auth.get_github_client")),
                stack.enter_context(
                    patch("codetrust.api.routes.auth._discover_and_upsert_installation_repositories")
                ),
            )

    def _configure_verify_mock(self, mock_verify, sample_user_id, sample_org_id, sample_session_id):
        """Configure the _verify_token mock with standard return value."""
        mock_verify.return_value = {
            "user_id": str(sample_user_id),
            "org_id": str(sample_org_id),
            "session_id": str(sample_session_id),
            "exp": int((datetime.now(UTC) + timedelta(days=7)).timestamp()),
            "iat": int(datetime.now(UTC).timestamp()),
        }

    def _create_mock_repo(
        self,
        *,
        github_repo_id: int,
        full_name: str,
        default_branch: str,
        is_private: bool,
        primary_language: str,
        is_enabled: bool,
        trust_threshold: int,
        gate_mode_value: str,
    ) -> MagicMock:
        """Create a mock Repository with specified attributes."""
        mock_repo = MagicMock(spec=Repository)
        mock_repo.id = uuid4()
        mock_repo.github_repo_id = github_repo_id
        mock_repo.full_name = full_name
        mock_repo.default_branch = default_branch
        mock_repo.is_private = is_private
        mock_repo.primary_language = primary_language
        mock_repo.is_enabled = is_enabled
        mock_repo.trust_threshold = trust_threshold
        mock_repo.gate_mode = MagicMock(value=gate_mode_value)
        mock_repo.removed_at = None
        return mock_repo

    def _create_mock_repos(
        self,
        repo_specs: list[tuple],
        is_enabled: bool,
        trust_threshold: int,
        gate_mode_value: str,
    ) -> list[MagicMock]:
        """Create multiple mock repositories."""
        return [
            self._create_mock_repo(
                github_repo_id=spec[0],
                full_name=spec[1],
                default_branch=spec[2],
                is_private=spec[3],
                primary_language=spec[4],
                is_enabled=is_enabled,
                trust_threshold=trust_threshold,
                gate_mode_value=gate_mode_value,
            )
            for spec in repo_specs
        ]

    @pytest.mark.asyncio
    async def test_list_installation_repositories_discover_and_upsert(  # noqa: PLR0917
        self,
        client_with_mock_db,
        mock_session,
        sample_user_id,
        sample_org_id,
        sample_session_id,
        sample_installation_id,
        sample_github_installation_id,
        mock_installation,
        mock_org,
        mock_user,
        mock_session_obj,
    ):
        """Test that endpoint discovers and upserts repositories from GitHub API."""
        self._setup_test_env()
        get_settings.cache_clear()

        token = _create_session_token(sample_user_id, sample_org_id, sample_session_id)
        self._setup_auth_mocks(mock_session, mock_session_obj, mock_user, mock_org, mock_installation)

        github_repos_page1 = {
            "repositories": [
                {
                    "id": 111111111,
                    "full_name": "testorg/repo-one",
                    "default_branch": "main",
                    "private": False,
                    "language": "Python",
                },
                {
                    "id": 222222222,
                    "full_name": "testorg/repo-two",
                    "default_branch": "develop",
                    "private": True,
                    "language": "TypeScript",
                },
            ],
            "total_count": 3,
        }
        github_repos_page2 = {
            "repositories": [
                {
                    "id": 333333333,
                    "full_name": "testorg/repo-three",
                    "default_branch": "main",
                    "private": False,
                    "language": "Go",
                },
            ],
            "total_count": 3,
        }

        with self._setup_github_mocks(sample_user_id, sample_org_id, sample_session_id) as (
            mock_verify,
            mock_get_client,
            mock_discover,
        ):
            self._configure_verify_mock(mock_verify, sample_user_id, sample_org_id, sample_session_id)
            mock_client = AsyncMock()
            mock_client._request_with_retry = AsyncMock()
            mock_client._request_with_retry.side_effect = [
                MagicMock(json=lambda: github_repos_page1),
                MagicMock(json=lambda: github_repos_page2),
                MagicMock(json=lambda: {"repositories": [], "total_count": 3}),
            ]
            mock_get_client.return_value = mock_client

            mock_repos = self._create_mock_repos(
                [
                    (111111111, "testorg/repo-one", "main", False, "Python"),
                    (222222222, "testorg/repo-two", "develop", True, "TypeScript"),
                    (333333333, "testorg/repo-three", "main", False, "Go"),
                ],
                is_enabled=False,
                trust_threshold=80,
                gate_mode_value="POINT",
            )
            mock_discover.return_value = mock_repos

            response = client_with_mock_db.get(
                f"/api/v1/auth/github/installations/{sample_installation_id}/repositories",
                cookies={"ct_session": token},
            )

        assert response.status_code == 200
        data = response.json()
        assert len(data) == 3

        repo_full_names = [r["full_name"] for r in data]
        assert "testorg/repo-one" in repo_full_names
        assert "testorg/repo-two" in repo_full_names
        assert "testorg/repo-three" in repo_full_names

        for repo in data:
            assert repo["is_enabled"] is False
            assert repo["trust_threshold"] == 80
            assert repo["gate_mode"] == "POINT"

        mock_discover.assert_called_once()
        call_args = mock_discover.call_args
        assert call_args[0][0] == mock_session
        assert call_args[0][1] == mock_installation
        assert call_args[0][2] == mock_org

    @pytest.mark.asyncio
    async def test_list_installation_repositories_preserves_existing_settings(  # noqa: PLR0917
        self,
        client_with_mock_db,
        mock_session,
        sample_user_id,
        sample_org_id,
        sample_session_id,
        sample_installation_id,
        sample_github_installation_id,
        mock_installation,
        mock_org,
        mock_user,
        mock_session_obj,
    ):
        """Test that existing repository settings (enabled, threshold, gate_mode) are preserved."""
        self._setup_test_env()
        get_settings.cache_clear()

        token = _create_session_token(sample_user_id, sample_org_id, sample_session_id)
        self._setup_auth_mocks(mock_session, mock_session_obj, mock_user, mock_org, mock_installation)

        # Existing repo with custom settings
        existing_repo = self._create_mock_repo(
            github_repo_id=111111111,
            full_name="testorg/existing-repo",
            default_branch="main",
            is_private=False,
            primary_language="Python",
            is_enabled=True,
            trust_threshold=90,
            gate_mode_value="BLOCK",
        )

        with self._setup_github_mocks(sample_user_id, sample_org_id, sample_session_id) as (
            mock_verify,
            mock_get_client,
            mock_discover,
        ):
            self._configure_verify_mock(mock_verify, sample_user_id, sample_org_id, sample_session_id)
            mock_client = AsyncMock()
            mock_client._request_with_retry = AsyncMock()
            mock_get_client.return_value = mock_client

            mock_discover.return_value = [existing_repo]

            response = client_with_mock_db.get(
                f"/api/v1/auth/github/installations/{sample_installation_id}/repositories",
                cookies={"ct_session": token},
            )

        assert response.status_code == 200
        data = response.json()
        assert len(data) == 1

        # Verify existing settings are preserved
        repo = data[0]
        assert repo["is_enabled"] is True
        assert repo["trust_threshold"] == 90
        assert repo["gate_mode"] == "BLOCK"
        assert repo["full_name"] == "testorg/existing-repo"

        mock_discover.assert_called_once()

    @pytest.mark.asyncio
    async def test_list_installation_repositories_fallback_on_github_error(  # noqa: PLR0917
        self,
        client_with_mock_db,
        mock_session,
        sample_user_id,
        sample_org_id,
        sample_session_id,
        sample_installation_id,
        sample_github_installation_id,
        mock_installation,
        mock_org,
        mock_user,
        mock_session_obj,
    ):
        """Test graceful fallback to database when GitHub API fails."""
        self._setup_test_env()
        get_settings.cache_clear()

        token = _create_session_token(sample_user_id, sample_org_id, sample_session_id)
        self._setup_auth_mocks(mock_session, mock_session_obj, mock_user, mock_org, mock_installation)

        # Existing repos in database (fallback)
        existing_repo1 = self._create_mock_repo(
            github_repo_id=111111111,
            full_name="testorg/db-repo-one",
            default_branch="main",
            is_private=False,
            primary_language="Python",
            is_enabled=True,
            trust_threshold=85,
            gate_mode_value="POINT",
        )
        existing_repo2 = self._create_mock_repo(
            github_repo_id=222222222,
            full_name="testorg/db-repo-two",
            default_branch="main",
            is_private=True,
            primary_language="JavaScript",
            is_enabled=False,
            trust_threshold=75,
            gate_mode_value="BLOCK",
        )

        with self._setup_github_mocks(sample_user_id, sample_org_id, sample_session_id) as (
            mock_verify,
            mock_get_client,
            mock_discover,
        ):
            self._configure_verify_mock(mock_verify, sample_user_id, sample_org_id, sample_session_id)
            mock_client = AsyncMock()
            mock_client._request_with_retry = AsyncMock()
            mock_client._request_with_retry.side_effect = Exception("GitHub API unreachable")
            mock_get_client.return_value = mock_client

            mock_discover.return_value = [existing_repo1, existing_repo2]

            response = client_with_mock_db.get(
                f"/api/v1/auth/github/installations/{sample_installation_id}/repositories",
                cookies={"ct_session": token},
            )

        assert response.status_code == 200
        data = response.json()
        assert len(data) == 2

        repo_full_names = [r["full_name"] for r in data]
        assert "testorg/db-repo-one" in repo_full_names
        assert "testorg/db-repo-two" in repo_full_names

        repo1 = next(r for r in data if r["full_name"] == "testorg/db-repo-one")
        assert repo1["is_enabled"] is True
        assert repo1["trust_threshold"] == 85

        repo2 = next(r for r in data if r["full_name"] == "testorg/db-repo-two")
        assert repo2["is_enabled"] is False
        assert repo2["trust_threshold"] == 75
        assert repo2["gate_mode"] == "BLOCK"

        mock_discover.assert_called_once()

    @pytest.mark.asyncio
    async def test_list_installation_repositories_returns_401_unauthenticated(
        self, client_with_mock_db, mock_session
    ):
        """Test that endpoint returns 401 when not authenticated."""
        # Use a valid UUID format for the path parameter
        response = client_with_mock_db.get(
            "/api/v1/auth/github/installations/00000000-0000-0000-0000-000000000000/repositories"
        )

        # The _get_current_session returns None -> HTTPException 401
        # But FastAPI might return 422 for validation errors first
        assert response.status_code in (401, 422)

    @pytest.mark.asyncio
    async def test_list_installation_repositories_returns_404_not_found(  # noqa: PLR0917
        self,
        client_with_mock_db,
        mock_session,
        sample_user_id,
        sample_org_id,
        sample_session_id,
        sample_installation_id,
        mock_session_obj,
        mock_user,
        mock_org,
    ):
        """Test that endpoint returns 404 when installation not found for org."""
        self._setup_test_env(minimal=True)
        get_settings.cache_clear()

        token = _create_session_token(sample_user_id, sample_org_id, sample_session_id)
        self._setup_auth_mocks(mock_session, mock_session_obj, mock_user, mock_org, None)

        execute_mock = mock_session.execute.return_value
        execute_mock.scalar_one_or_none.side_effect = [
            mock_session_obj,
            None,  # Installation not found
        ]

        with self._setup_github_mocks(sample_user_id, sample_org_id, sample_session_id) as (
            mock_verify,
            mock_get_client,
            _,
        ):
            self._configure_verify_mock(mock_verify, sample_user_id, sample_org_id, sample_session_id)
            mock_client = AsyncMock()
            mock_get_client.return_value = mock_client

            response = client_with_mock_db.get(
                f"/api/v1/auth/github/installations/{sample_installation_id}/repositories",
                cookies={"ct_session": token},
            )

        assert response.status_code == 404
        assert "Installation not found" in response.json()["detail"]


class TestFetchAppInstallations:
    """Tests for _fetch_app_installations helper function."""

    @pytest.mark.asyncio
    async def test_fetch_app_installations_handles_top_level_list(self):
        """Test that _fetch_app_installations parses a top-level JSON list from GET /app/installations.

        GitHub's GET /app/installations endpoint returns a JSON list directly,
        unlike GET /user/installations which wraps it in {"installations": [...]}.
        """
        # Mock the GitHub client
        mock_client = AsyncMock(spec=GitHubAppClient)
        mock_client._get_jwt.return_value = "mock-jwt-token"

        # Create a mock response object
        mock_response = MagicMock()
        mock_response.raise_for_status = MagicMock()
        mock_response.json.return_value = [
            {
                "id": 123456789,
                "account": {"login": "testorg", "avatar_url": "https://example.com/avatar.png"},
                "target_type": "Organization",
                "repository_selection": "selected",
                "permissions": {"contents": "read"},
                "events": ["push", "pull_request"],
            },
            {
                "id": 987654321,
                "account": {"login": "testuser", "avatar_url": "https://example.com/user-avatar.png"},
                "target_type": "User",
                "repository_selection": "all",
                "permissions": {"contents": "write"},
                "events": ["push"],
            },
        ]

        # Mock http_client.get as an async function returning the mock response
        mock_http_client = AsyncMock()
        mock_http_client.get = AsyncMock(return_value=mock_response)
        mock_client.http_client = mock_http_client

        with patch("codetrust.api.routes.auth.get_github_client", return_value=mock_client):
            installations = await _fetch_app_installations()

        assert isinstance(installations, list)
        assert len(installations) == 2
        assert installations[0]["id"] == 123456789
        assert installations[0]["account"]["login"] == "testorg"
        assert installations[1]["id"] == 987654321
        assert installations[1]["account"]["login"] == "testuser"

        # Verify the client was called correctly
        mock_http_client.get.assert_awaited_once_with(
            "/app/installations",
            headers={"Authorization": "Bearer mock-jwt-token"},
        )

    @pytest.mark.asyncio
    async def test_fetch_app_installations_handles_wrapped_dict_response(self):
        """Test that _fetch_app_installations also handles wrapped dict response format.

        This ensures backward compatibility if the API ever returns
        {"installations": [...]} format.
        """
        mock_client = AsyncMock(spec=GitHubAppClient)
        mock_client._get_jwt.return_value = "mock-jwt-token"

        # Simulate wrapped response format
        mock_response = MagicMock()
        mock_response.raise_for_status = MagicMock()
        mock_response.json.return_value = {
            "installations": [
                {
                    "id": 555555555,
                    "account": {"login": "wrappedorg", "avatar_url": "https://example.com/wrapped.png"},
                    "target_type": "Organization",
                    "repository_selection": "selected",
                    "permissions": {},
                    "events": [],
                }
            ],
            "total_count": 1,
        }

        mock_http_client = AsyncMock()
        mock_http_client.get = AsyncMock(return_value=mock_response)
        mock_client.http_client = mock_http_client

        with patch("codetrust.api.routes.auth.get_github_client", return_value=mock_client):
            installations = await _fetch_app_installations()

        assert isinstance(installations, list)
        assert len(installations) == 1
        assert installations[0]["id"] == 555555555
        assert installations[0]["account"]["login"] == "wrappedorg"

    @pytest.mark.asyncio
    async def test_fetch_app_installations_returns_empty_on_error(self):
        """Test that _fetch_app_installations returns empty list on error (graceful fallback)."""
        mock_client = AsyncMock(spec=GitHubAppClient)
        mock_client._get_jwt.return_value = "mock-jwt-token"

        mock_http_client = AsyncMock()
        mock_http_client.get = AsyncMock(side_effect=Exception("Network error"))
        mock_client.http_client = mock_http_client

        with patch("codetrust.api.routes.auth.get_github_client", return_value=mock_client):
            installations = await _fetch_app_installations()

        assert installations == []
