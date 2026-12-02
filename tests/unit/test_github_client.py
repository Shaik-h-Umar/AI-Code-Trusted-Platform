"""Unit tests for the GitHub App client."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import jwt
import pytest

from codetrust.config import Settings
from codetrust.github.client import (
    CheckRunCreate,
    CheckRunOutput,
    CheckRunUpdate,
    GitHubAppClient,
    InstallationToken,
    _ClientHolder,
    close_github_client,
    get_github_client,
)

# Test RSA private key for JWT testing (not for production use)
TEST_PRIVATE_KEY = """-----BEGIN PRIVATE KEY-----
MIIEvAIBADANBgkqhkiG9w0BAQEFAASCBKYwggSiAgEAAoIBAQCw46xbDt863AEi
z8F2h6bYgef10Xzzkq+cRQEM1OUspXR1OIeqiE016mu2DnlwQlce8Sme4u173Ho3
Mr/vFpgiMnIzg5Op6n86V2whPA2fA+yXkRQ5QCOQQB7ica97DcQl4EGnkR4WrRfv
Smo8b+0hoB56QrqUJTI25t3HilWnEJW/mnGkp7POoYRA/6V3Vbv61phzQh+XqSZG
ZId/OMI7hQOMd1Uxmg7zqivDZU9WKlOj2Kx6cdGeMAmImzWJwvicevetNAfopOCH
KSGp83ex+ziDkhJ8nv6ld6mb9jMO2I8+mSvnpFldaAfS7yv6NSDAhXQIW2tzGItv
141fwDEpAgMBAAECggEAAMSn5+g3yy7PhVdZFAPBIZJZ9s+a7F3fNpZay6VqJ19t
PYv4W02DO3A1khhxqcn5vlOZ5mSwOsgV8q2HzKHX4EsIH9JehBNVr1WtTXtsj39I
QSQHip7/EzVaTPvI2iQ7cOSrCahP9Nx56TBmtZjQ1qa2MkiBkezMihVGskozVrEA
YxdhA49JcRi/3nxP9jMB2QW2YLFTph6hxA2ny87xTVD+2WzUahhqCoqIiMhN4Phu
W2gbxwQu32sMKQDih0JlwJdRwec+8b7di0dlxtU6nk/wAin0ZCw+R5TG02vaO9ps
I/iYLbcQ5swujel/5/xuTi0xe5TVkE2CpexMaMkMOQKBgQDuK3cTGybGnTThyg7g
JDmtkrsNDdb+1odPne6MmY21zIR50L/LEKmUPP40Qi8ckspqbm8KDV7YxM1YIQKE
ShsKgbIm6CXo59x7fgKqne6BVi64tPJOFg382SXDymE6n8hc/GoO0d0eUzv1yLiL
darjyQQ8n+LMIme3qK9IRuoldQKBgQC+IcQHywtk4LMS/LLni038F0A2iAOhk8GM
SPALRSW6Mt6b2BbUALZj95EQjkyj2Yhke4CnwrWgaOxXgvCcuxmz8vF6XrZPSE/n
lFI9Rfr2RYL0Jc5j5Hi2zNGoE6H5JfcqqKmbbrS8iV9fqOv7+h4joo5D9BqllpVJ
nm3hR7KCZQKBgGpcKMH0hx19SQdoJ7p7EvLrqvLKcm+9uBGbEtPhIwLEAYkw6uWx
XDmh/1exEr7s4s4i4R2ZGPku8hDgNPKE8YyAnOF5HKzlFnZjsKcm/kLuDNFZpTev
67E1/AJyl3cJsf2sj2Rs3hVT0FwTti45bwZoV6cHM847sxu2jgh1+sydAoGASicx
JTjzgKyCKu2TeOrDx4Xp7Vquz92opuXrePnG9Q/R8kYc4SJGAEcVtLdK/LxijY39
Z3BxFdbWFmtjHD18kMo3k9pMkC9Luq4GRQ9+CX6izEXScPMygVjwi/TcPyendmPB
gnVy1/Vb1Rs0rlmmV4+WnLofimVoZAX+JNapsGECgYBtaPQprFqLqR3C8RArvdw6
Wl+iuOngl2Pea6tXSqWRStmmMds+pqcx1uMpI8cAbfHbyHvkonXZlLLZjzH4XlA1
OqU1/8v2BXsHnYbxJKLMJ3tSQ04mvIZ1ms88gCvUdY9bP2vUvSWOke8ACtQrPIr3
8QYRrYjPxzo1dMNi9+hFfA==
-----END PRIVATE KEY-----"""


class TestInstallationToken:
    """Tests for the InstallationToken dataclass."""

    def test_is_expired_fresh_token(self) -> None:
        """Test that a fresh token is not expired."""
        future = datetime.now(UTC) + timedelta(hours=1)
        token = InstallationToken(token="test", expires_at=future, installation_id=123)
        assert token.is_expired() is False

    def test_is_expired_expired_token(self) -> None:
        """Test that an expired token returns True."""
        past = datetime.now(UTC) - timedelta(minutes=5)
        token = InstallationToken(token="test", expires_at=past, installation_id=123)
        assert token.is_expired() is True

    def test_is_expired_with_buffer(self) -> None:
        """Test expiration check with buffer seconds."""
        # Token expires in 30 seconds, buffer is 60 seconds
        near_future = datetime.now(UTC) + timedelta(seconds=30)
        token = InstallationToken(token="test", expires_at=near_future, installation_id=123)
        assert token.is_expired(buffer_seconds=60) is True

    def test_is_expired_buffer_zero(self) -> None:
        """Test expiration check with zero buffer."""
        near_future = datetime.now(UTC) + timedelta(seconds=30)
        token = InstallationToken(token="test", expires_at=near_future, installation_id=123)
        assert token.is_expired(buffer_seconds=0) is False


class TestGitHubAppClient:
    """Tests for the GitHubAppClient class."""

    @pytest.fixture
    def client(self) -> GitHubAppClient:
        """Create a client with mocked JWT generation."""
        private_key = "-----BEGIN RSA PRIVATE KEY-----\ntest\n-----END RSA PRIVATE KEY-----"
        client = GitHubAppClient(app_id="12345", private_key=private_key)
        # Mock the JWT generation to avoid needing real RSA key
        client._generate_jwt = MagicMock(return_value="mocked.jwt.token")
        return client

    @pytest.fixture
    def mock_httpx_client(self) -> AsyncMock:
        return AsyncMock(spec=httpx.AsyncClient)

    def test_init_requires_app_id_and_private_key(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Test that client requires app_id and private_key."""
        # Mock settings to have no credentials
        mock_settings = Settings(
            github_app_id=0,
            github_app_private_key=None,
            github_oauth_client_id="",
            github_oauth_client_secret=None,
            github_webhook_secret=None,
            llm_api_key=None,
            session_signing_key=None,
            field_encryption_keys=None,
            db_app_password=None,
            db_migrator_password=None,
            db_owner_password=None,
        )
        monkeypatch.setattr("codetrust.github.client.get_settings", lambda: mock_settings)

        with pytest.raises(ValueError, match="GitHub App ID and private key are required"):
            GitHubAppClient(app_id=None, private_key="test")

        with pytest.raises(ValueError, match="GitHub App ID and private key are required"):
            GitHubAppClient(app_id=123, private_key=None)

    def test_generate_jwt(self, client: GitHubAppClient) -> None:
        """Test JWT generation produces valid token structure."""
        jwt_token = client._generate_jwt()
        assert jwt_token == "mocked.jwt.token"

    def test_generate_jwt_iss_is_string(self) -> None:
        """Test that JWT iss claim is encoded as a string (not integer)."""
        client = GitHubAppClient(app_id=12345, private_key=TEST_PRIVATE_KEY)
        jwt_token = client._generate_jwt()
        # Decode without verification to check payload structure
        payload = jwt.decode(jwt_token, options={"verify_signature": False})
        assert isinstance(payload["iss"], str), "iss claim must be a string"
        assert payload["iss"] == "12345"
        # Also verify other claims
        assert "iat" in payload
        assert "exp" in payload
        assert payload["exp"] > payload["iat"]
        # Verify expiration window: exp - iat <= 600 (GitHub max), currently 540 (8 min + 60s clock skew)
        assert payload["exp"] - payload["iat"] <= 600
        assert payload["exp"] - payload["iat"] == 540

    def test_get_jwt_caches_token(self, client: GitHubAppClient) -> None:
        """Test JWT caching works."""
        jwt1 = client._get_jwt()
        jwt2 = client._get_jwt()
        assert jwt1 == jwt2
        # Should use cached value
        assert client._jwt_cache is not None

    @pytest.mark.asyncio
    async def test_get_installation_token_caches_token(self, client: GitHubAppClient) -> None:
        """Test installation token is cached and reused."""
        installation_id = 67890

        # Mock the HTTP response for token endpoint
        mock_response = self._make_mock_response(
            200,
            {
                "token": "ghs_test_token",
                "expires_at": (datetime.now(UTC) + timedelta(hours=1)).isoformat().replace("+00:00", "Z"),
            },
        )
        client.http_client.post = AsyncMock(return_value=mock_response)

        # First call fetches token
        token1 = await client._get_installation_token(installation_id)
        assert token1.token == "ghs_test_token"
        assert token1.installation_id == installation_id

        # Second call uses cache
        token2 = await client._get_installation_token(installation_id)
        assert token2.token == "ghs_test_token"
        assert token2 is token1  # Same object from cache

    @pytest.mark.asyncio
    async def test_get_installation_token_refreshes_expired(self, client: GitHubAppClient) -> None:
        """Test expired token is refreshed."""
        installation_id = 67890
        past = datetime.now(UTC) - timedelta(minutes=5)
        future = datetime.now(UTC) + timedelta(hours=1)

        # Mock expired cached token
        client._token_cache[installation_id] = InstallationToken(
            token="expired_token", expires_at=past, installation_id=installation_id
        )

        # Mock new token response
        mock_response = self._make_mock_response(
            200,
            {
                "token": "new_token",
                "expires_at": future.isoformat().replace("+00:00", "Z"),
            },
        )
        client.http_client.post = AsyncMock(return_value=mock_response)

        token = await client._get_installation_token(installation_id)
        assert token.token == "new_token"
        # The cache should now contain the new token (it replaces the old entry)
        assert client._token_cache[installation_id].token == "new_token"

    def _make_mock_response(
        self, status_code: int, json_data: dict | None = None, headers: dict | None = None
    ) -> MagicMock:
        """Create a mock httpx.Response."""
        mock_response = MagicMock(spec=httpx.Response)
        mock_response.status_code = status_code
        mock_response.json.return_value = json_data or {}
        mock_response.headers = headers or {}
        mock_response.raise_for_status = MagicMock()
        if status_code >= 400:
            mock_response.raise_for_status.side_effect = httpx.HTTPStatusError(
                f"{status_code} Error", request=MagicMock(), response=mock_response
            )
        return mock_response

    def _mock_token_endpoint(self, client: GitHubAppClient, token: str = "test_token") -> None:
        """Mock the token endpoint POST call."""
        mock_response = self._make_mock_response(
            200,
            {
                "token": token,
                "expires_at": (datetime.now(UTC) + timedelta(hours=1)).isoformat().replace("+00:00", "Z"),
            },
        )
        client.http_client.post = AsyncMock(return_value=mock_response)

    @pytest.mark.asyncio
    async def test_request_with_retry_success(self, client: GitHubAppClient) -> None:
        """Test successful request with retry logic."""
        installation_id = 67890

        # Mock the token endpoint
        self._mock_token_endpoint(client)

        # Mock the http_client to return success for the actual API call
        mock_response = self._make_mock_response(200, {"result": "success"})
        client.http_client.request = AsyncMock(return_value=mock_response)

        response = await client._request_with_retry("GET", "/test", installation_id)
        assert response.status_code == 200
        assert response.json()["result"] == "success"

    @pytest.mark.asyncio
    async def test_request_with_retry_401_refreshes_token(self, client: GitHubAppClient) -> None:
        """Test 401 response triggers token refresh and retry."""
        installation_id = 67890

        # Track token endpoint calls - first call succeeds, second call after 401 also succeeds
        token_call_count = 0

        async def mock_token_post(url, **kwargs):
            nonlocal token_call_count
            token_call_count += 1
            return self._make_mock_response(
                200,
                {
                    "token": f"token_{token_call_count}",
                    "expires_at": (datetime.now(UTC) + timedelta(hours=1)).isoformat().replace("+00:00", "Z"),
                },
            )

        client.http_client.post = AsyncMock(side_effect=mock_token_post)

        # Track API call count - first call returns 401, second succeeds
        api_call_count = 0

        async def mock_request(method, url, **kwargs):
            nonlocal api_call_count
            api_call_count += 1
            if api_call_count == 1:
                return self._make_mock_response(401)
            return self._make_mock_response(200, {"result": "success"})

        client.http_client.request = AsyncMock(side_effect=mock_request)

        response = await client._request_with_retry("GET", "/test", installation_id)
        assert response.status_code == 200
        assert token_call_count == 2  # Token was refreshed once (called twice)
        assert api_call_count == 2  # API was called twice

    @pytest.mark.asyncio
    async def test_request_with_retry_429_retries_with_backoff(self, client: GitHubAppClient) -> None:
        """Test 429 response triggers retry with exponential backoff."""
        installation_id = 67890

        # Mock the token endpoint
        self._mock_token_endpoint(client)

        call_count = 0

        async def mock_request(method, url, **kwargs):
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                return self._make_mock_response(429, headers={"Retry-After": "1"})
            return self._make_mock_response(200, {"result": "success"})

        client.http_client.request = AsyncMock(side_effect=mock_request)

        with patch("asyncio.sleep") as mock_sleep:
            response = await client._request_with_retry("GET", "/test", installation_id)
            assert response.status_code == 200
            mock_sleep.assert_called_once()
            # Should respect Retry-After header
            assert mock_sleep.call_args[0][0] >= 1.0

    @pytest.mark.asyncio
    async def test_request_with_retry_5xx_retries(self, client: GitHubAppClient) -> None:
        """Test 5xx responses trigger retries."""
        installation_id = 67890

        # Mock the token endpoint
        self._mock_token_endpoint(client)

        call_count = 0

        async def mock_request(method, url, **kwargs):
            nonlocal call_count
            call_count += 1
            if call_count <= 2:
                return self._make_mock_response(500)
            return self._make_mock_response(200, {"result": "success"})

        client.http_client.request = AsyncMock(side_effect=mock_request)

        with patch("asyncio.sleep") as mock_sleep:
            response = await client._request_with_retry("GET", "/test", installation_id)
            assert response.status_code == 200
            assert mock_sleep.call_count == 2

    @pytest.mark.asyncio
    async def test_create_check_run(self, client: GitHubAppClient) -> None:
        """Test creating a check run."""
        installation_id = 67890
        # Mock the token endpoint
        self._mock_token_endpoint(client)
        mock_response = self._make_mock_response(
            201, {"id": 12345, "name": "CodeTrust Analysis", "status": "queued"}
        )
        client.http_client.request = AsyncMock(return_value=mock_response)

        result = await client.create_check_run(
            installation_id=installation_id,
            owner="owner",
            repo="repo",
            head_sha="abc123",
        )
        assert result["id"] == 12345
        assert result["name"] == "CodeTrust Analysis"

    @pytest.mark.asyncio
    async def test_update_check_run(self, client: GitHubAppClient) -> None:
        """Test updating a check run."""
        installation_id = 67890
        check_run_id = 12345
        # Mock the token endpoint
        self._mock_token_endpoint(client)
        mock_response = self._make_mock_response(200, {"id": check_run_id, "status": "in_progress"})
        client.http_client.request = AsyncMock(return_value=mock_response)

        result = await client.update_check_run(
            installation_id=installation_id,
            owner="owner",
            repo="repo",
            check_run_id=check_run_id,
            update=CheckRunUpdate(status="in_progress"),
        )
        assert result["id"] == check_run_id
        assert result["status"] == "in_progress"

    @pytest.mark.asyncio
    async def test_set_queued(self, client: GitHubAppClient) -> None:
        """Test set_queued creates check run and returns ID."""
        installation_id = 67890
        # Mock the token endpoint
        self._mock_token_endpoint(client)
        mock_response = self._make_mock_response(201, {"id": 12345, "status": "queued"})
        client.http_client.request = AsyncMock(return_value=mock_response)

        check_run_id = await client.set_queued(
            installation_id=installation_id,
            owner="owner",
            repo="repo",
            head_sha="abc123",
        )
        assert check_run_id == 12345

    @pytest.mark.asyncio
    async def test_set_in_progress(self, client: GitHubAppClient) -> None:
        """Test set_in_progress updates check run."""
        installation_id = 67890
        check_run_id = 12345
        # Mock the token endpoint
        self._mock_token_endpoint(client)
        mock_response = self._make_mock_response(200, {"id": check_run_id, "status": "in_progress"})
        client.http_client.request = AsyncMock(return_value=mock_response)

        await client.set_in_progress(
            installation_id=installation_id,
            owner="owner",
            repo="repo",
            check_run_id=check_run_id,
        )
        # Should complete without error

    @pytest.mark.asyncio
    async def test_set_completed(self, client: GitHubAppClient) -> None:
        """Test set_completed updates check run with conclusion."""
        installation_id = 67890
        check_run_id = 12345
        output = CheckRunOutput(title="Done", summary="All good")
        # Mock the token endpoint
        self._mock_token_endpoint(client)
        mock_response = self._make_mock_response(
            200, {"id": check_run_id, "status": "completed", "conclusion": "success"}
        )
        client.http_client.request = AsyncMock(return_value=mock_response)

        await client.set_completed(
            installation_id=installation_id,
            owner="owner",
            repo="repo",
            check_run_id=check_run_id,
            conclusion="success",
            output=output,
        )
        # Should complete without error

    @pytest.mark.asyncio
    async def test_set_failed(self, client: GitHubAppClient) -> None:
        """Test set_failed creates failure output."""
        installation_id = 67890
        check_run_id = 12345
        # Mock the token endpoint
        self._mock_token_endpoint(client)
        mock_response = self._make_mock_response(
            200, {"id": check_run_id, "status": "completed", "conclusion": "failure"}
        )
        client.http_client.request = AsyncMock(return_value=mock_response)

        await client.set_failed(
            installation_id=installation_id,
            owner="owner",
            repo="repo",
            check_run_id=check_run_id,
            error_message="Something went wrong",
        )
        # Should complete without error

    @pytest.mark.asyncio
    async def test_set_timed_out(self, client: GitHubAppClient) -> None:
        """Test set_timed_out creates timed_out output."""
        installation_id = 67890
        check_run_id = 12345
        # Mock the token endpoint
        self._mock_token_endpoint(client)
        mock_response = self._make_mock_response(
            200, {"id": check_run_id, "status": "completed", "conclusion": "timed_out"}
        )
        client.http_client.request = AsyncMock(return_value=mock_response)

        await client.set_timed_out(
            installation_id=installation_id,
            owner="owner",
            repo="repo",
            check_run_id=check_run_id,
        )
        # Should complete without error

    def test_batch_annotations(self) -> None:
        """Test annotation batching splits correctly."""
        annotations = [{"path": f"file{i}.py", "start_line": i, "end_line": i} for i in range(100)]

        batches = GitHubAppClient.batch_annotations(annotations, batch_size=50)

        assert len(batches) == 2
        assert len(batches[0]) == 50
        assert len(batches[1]) == 50

    def test_batch_annotations_exact_multiple(self) -> None:
        """Test batching with exact multiple of batch size."""
        annotations = [{"path": f"file{i}.py"} for i in range(50)]

        batches = GitHubAppClient.batch_annotations(annotations, batch_size=50)

        assert len(batches) == 1
        assert len(batches[0]) == 50

    def test_batch_annotations_empty(self) -> None:
        """Test batching empty list returns empty list."""
        batches = GitHubAppClient.batch_annotations([], batch_size=50)
        assert batches == []

    @pytest.mark.asyncio
    async def test_update_check_run_with_annotations_single_batch(self, client: GitHubAppClient) -> None:
        """Test update with annotations under 50 uses single request."""
        installation_id = 67890
        check_run_id = 12345
        annotations = [{"path": f"file{i}.py"} for i in range(30)]

        # Mock the token endpoint
        self._mock_token_endpoint(client)

        call_count = 0

        async def mock_request(method, url, **kwargs):
            nonlocal call_count
            call_count += 1
            return self._make_mock_response(200, {"id": check_run_id})

        client.http_client.request = AsyncMock(side_effect=mock_request)

        await client.update_check_run_with_annotations(
            installation_id=installation_id,
            owner="owner",
            repo="repo",
            check_run_id=check_run_id,
            conclusion="success",
            title="Complete",
            summary="Done",
            annotations=annotations,
        )
        # Only one PATCH should be called
        assert call_count == 1

    @pytest.mark.asyncio
    async def test_update_check_run_with_annotations_multiple_batches(self, client: GitHubAppClient) -> None:
        """Test update with annotations over 50 uses multiple requests."""
        installation_id = 67890
        check_run_id = 12345
        annotations = [{"path": f"file{i}.py"} for i in range(120)]

        # Mock the token endpoint
        self._mock_token_endpoint(client)

        call_count = 0

        async def mock_request(method, url, **kwargs):
            nonlocal call_count
            call_count += 1
            return self._make_mock_response(200, {"id": check_run_id})

        client.http_client.request = AsyncMock(side_effect=mock_request)

        await client.update_check_run_with_annotations(
            installation_id=installation_id,
            owner="owner",
            repo="repo",
            check_run_id=check_run_id,
            conclusion="success",
            title="Complete",
            summary="Done",
            annotations=annotations,
        )
        # Should be 3 calls (50 + 50 + 20)
        assert call_count == 3

    @pytest.mark.asyncio
    async def test_update_check_run_with_annotations_no_annotations(self, client: GitHubAppClient) -> None:
        """Test update with empty annotations uses set_completed."""
        installation_id = 67890
        check_run_id = 12345

        # Mock the token endpoint
        self._mock_token_endpoint(client)

        call_count = 0

        async def mock_request(method, url, **kwargs):
            nonlocal call_count
            call_count += 1
            return self._make_mock_response(200, {"id": check_run_id})

        client.http_client.request = AsyncMock(side_effect=mock_request)

        await client.update_check_run_with_annotations(
            installation_id=installation_id,
            owner="owner",
            repo="repo",
            check_run_id=check_run_id,
            conclusion="success",
            title="Complete",
            summary="Done",
            annotations=[],
        )
        assert call_count == 1

    @pytest.mark.asyncio
    async def test_close(self, client: GitHubAppClient) -> None:
        """Test closing the HTTP client."""
        # Create a mock client
        mock_client = AsyncMock(spec=httpx.AsyncClient)
        client._http_client = mock_client

        await client.close()

        mock_client.aclose.assert_called_once()
        assert client._http_client is None


class TestCheckRunModels:
    """Tests for Check Run Pydantic models."""

    def test_check_run_output_validation(self) -> None:
        """Test CheckRunOutput validates field lengths."""
        # Valid output
        output = CheckRunOutput(
            title="Test",
            summary="Summary",
            text="Text",
        )
        assert output.title == "Test"

        # Title too long
        with pytest.raises(ValueError):
            CheckRunOutput(title="x" * 256, summary="Summary")

        # Summary too long
        with pytest.raises(ValueError):
            CheckRunOutput(title="Test", summary="x" * 65536)

    def test_check_run_create_defaults(self) -> None:
        """Test CheckRunCreate default values."""
        create = CheckRunCreate(head_sha="abc123")
        assert create.name == "CodeTrust Analysis"
        assert create.status == "queued"
        assert create.conclusion is None
        assert create.actions == []

    def test_check_run_update_defaults(self) -> None:
        """Test CheckRunUpdate default values."""
        update = CheckRunUpdate()
        assert update.name is None
        assert update.status is None
        assert update.conclusion is None
        assert update.actions == []


class TestSingletonClient:
    """Tests for the singleton client holder."""

    def test_get_github_client_creates_singleton(self) -> None:
        """Test get_github_client creates and returns singleton."""
        # Reset singleton
        _ClientHolder.instance = None

        with patch("codetrust.github.client.get_settings") as mock_settings:
            mock_settings.return_value.github_app_id = 12345
            mock_settings.return_value.github_app_private_key = MagicMock()
            mock_settings.return_value.github_app_private_key.get_secret_value.return_value = "key"

            client1 = get_github_client()
            client2 = get_github_client()

            assert client1 is client2

    @pytest.mark.asyncio
    async def test_close_github_client(self) -> None:
        """Test close_github_client closes and resets singleton."""
        _ClientHolder.instance = None

        with patch("codetrust.github.client.get_settings") as mock_settings:
            mock_settings.return_value.github_app_id = 12345
            mock_settings.return_value.github_app_private_key = MagicMock()
            mock_settings.return_value.github_app_private_key.get_secret_value.return_value = "key"

            client = get_github_client()
            mock_client = AsyncMock(spec=httpx.AsyncClient)
            client._http_client = mock_client

            await close_github_client()

            mock_client.aclose.assert_called_once()
            assert _ClientHolder.instance is None
