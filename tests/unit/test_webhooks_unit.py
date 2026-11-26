"""Unit tests for GitHub webhook handling."""

from __future__ import annotations

import hmac
import json
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import HTTPException
from starlette.datastructures import Headers

from codetrust.db.models.base import TriggerType
from codetrust.domain.webhooks import (
    extract_installation_id,
    extract_pull_request_info,
    extract_repository_info,
    map_event_to_trigger_type,
    parse_github_event,
    should_process_pr_event,
    verify_signature,
)


class TestVerifySignature:
    """Tests for HMAC-SHA256 signature verification."""

    @pytest.fixture
    def webhook_secret(self) -> bytes:
        return b"test-secret-key"

    @pytest.fixture
    def sample_payload(self) -> dict[str, Any]:
        return {
            "action": "opened",
            "pull_request": {"number": 1, "id": 123},
            "repository": {"id": 456, "full_name": "owner/repo"},
            "installation": {"id": 789},
        }

    @pytest.mark.asyncio
    async def test_verify_signature_valid(self, webhook_secret, sample_payload):
        """Test valid signature verification."""
        body = json.dumps(sample_payload).encode("utf-8")
        expected_sig = hmac.new(webhook_secret, body, "sha256").hexdigest()
        signature_header = f"sha256={expected_sig}"

        mock_request = AsyncMock()
        mock_request.body = AsyncMock(return_value=body)
        mock_request.headers = Headers({"X-Hub-Signature-256": signature_header})

        with patch("codetrust.domain.webhooks.get_settings") as mock_settings:
            mock_settings.return_value.get_webhook_secret_bytes.return_value = webhook_secret
            result = await verify_signature(mock_request, signature_header)

        assert result == body

    @pytest.mark.asyncio
    async def test_verify_signature_invalid(self, webhook_secret, sample_payload):
        """Test invalid signature raises HTTPException."""
        body = json.dumps(sample_payload).encode("utf-8")
        signature_header = "sha256=invalidsignature"

        mock_request = AsyncMock()
        mock_request.body = AsyncMock(return_value=body)
        mock_request.headers = Headers({"X-Hub-Signature-256": signature_header})

        with patch("codetrust.domain.webhooks.get_settings") as mock_settings:
            mock_settings.return_value.get_webhook_secret_bytes.return_value = webhook_secret

            with pytest.raises(HTTPException) as exc_info:
                await verify_signature(mock_request, signature_header)

            assert exc_info.value.status_code == 401
            assert "Invalid webhook signature" in str(exc_info.value.detail)

    @pytest.mark.asyncio
    async def test_verify_signature_missing_header(self, webhook_secret, sample_payload):
        """Test missing signature header raises HTTPException."""
        body = json.dumps(sample_payload).encode("utf-8")

        mock_request = AsyncMock()
        mock_request.body = AsyncMock(return_value=body)
        mock_request.headers = Headers({})

        with patch("codetrust.domain.webhooks.get_settings") as mock_settings:
            mock_settings.return_value.get_webhook_secret_bytes.return_value = webhook_secret

            with pytest.raises(HTTPException) as exc_info:
                await verify_signature(mock_request, "")

            assert exc_info.value.status_code == 401
            assert "Missing X-Hub-Signature-256 header" in str(exc_info.value.detail)

    @pytest.mark.asyncio
    async def test_verify_signature_no_secret_configured(self, sample_payload):
        """Test verification skipped when no secret configured."""
        body = json.dumps(sample_payload).encode("utf-8")

        mock_request = AsyncMock()
        mock_request.body = AsyncMock(return_value=body)
        mock_request.headers = Headers({})

        with patch("codetrust.domain.webhooks.get_settings") as mock_settings:
            mock_settings.return_value.get_webhook_secret_bytes.return_value = b""

            result = await verify_signature(mock_request, "sha256=anything")
            assert result == body


class TestParseGithubEvent:
    """Tests for GitHub event payload parsing."""

    def test_parse_valid_json(self):
        """Test parsing valid JSON payload."""
        payload_dict = {"action": "opened", "number": 1}
        body = json.dumps(payload_dict).encode("utf-8")

        result = parse_github_event(body, "pull_request", "delivery-123")

        assert result["action"] == "opened"
        assert result["number"] == 1
        assert result["_github_event"] == "pull_request"
        assert result["_github_delivery"] == "delivery-123"

    def test_parse_invalid_json(self):
        """Test parsing invalid JSON raises HTTPException."""
        body = b"not valid json"

        with pytest.raises(HTTPException) as exc_info:
            parse_github_event(body, "pull_request", "delivery-123")

        assert exc_info.value.status_code == 400
        assert "Invalid JSON payload" in str(exc_info.value.detail)

    def test_parse_missing_event_header(self):
        """Test missing X-GitHub-Event header raises HTTPException."""
        body = json.dumps({"action": "opened"}).encode("utf-8")

        with pytest.raises(HTTPException) as exc_info:
            parse_github_event(body, "", "delivery-123")

        assert exc_info.value.status_code == 400
        assert "Missing X-GitHub-Event header" in str(exc_info.value.detail)


class TestExtractInstallationId:
    """Tests for installation ID extraction."""

    def test_extract_from_payload(self):
        """Test extracting installation ID from payload."""
        payload = {"installation": {"id": 12345}}
        assert extract_installation_id(payload) == 12345

    def test_extract_missing_installation(self):
        """Test missing installation returns None."""
        payload = {"repository": {"id": 456}}
        assert extract_installation_id(payload) is None

    def test_extract_none_installation(self):
        """Test None installation returns None."""
        payload = {"installation": None}
        assert extract_installation_id(payload) is None


class TestExtractRepositoryInfo:
    """Tests for repository info extraction."""

    def test_extract_repo_info(self):
        """Test extracting repository ID and full name."""
        payload = {"repository": {"id": 456, "full_name": "owner/repo"}}
        repo_id, full_name = extract_repository_info(payload)
        assert repo_id == 456
        assert full_name == "owner/repo"

    def test_extract_missing_repo(self):
        """Test missing repository returns None, None."""
        payload = {"installation": {"id": 123}}
        repo_id, full_name = extract_repository_info(payload)
        assert repo_id is None
        assert full_name is None


class TestExtractPullRequestInfo:
    """Tests for pull request info extraction."""

    def test_extract_pr_info(self):
        """Test extracting pull request information."""
        payload = {
            "pull_request": {
                "number": 42,
                "id": 12345,
                "title": "Test PR",
                "state": "open",
                "draft": False,
                "base": {"ref": "main"},
                "head": {
                    "ref": "feature",
                    "sha": "abc123",
                    "repo": {"full_name": "owner/repo", "fork": False},
                },
                "user": {"login": "author"},
                "created_at": "2024-01-01T00:00:00Z",
                "updated_at": "2024-01-01T01:00:00Z",
                "closed_at": None,
                "merged_at": None,
            },
            "sender": {"type": "User"},
        }

        result = extract_pull_request_info(payload)

        assert result is not None
        assert result["number"] == 42
        assert result["github_pr_id"] == 12345
        assert result["title"] == "Test PR"
        assert result["state"] == "open"
        assert result["is_draft"] is False
        assert result["base_ref"] == "main"
        assert result["head_ref"] == "feature"
        assert result["head_sha"] == "abc123"
        assert result["head_repo_full_name"] == "owner/repo"
        assert result["author_login"] == "author"
        assert result["is_fork"] is False

    def test_extract_no_pr(self):
        """Test missing pull_request returns None."""
        payload = {"repository": {"id": 456}}
        assert extract_pull_request_info(payload) is None


class TestMapEventToTriggerType:
    """Tests for mapping GitHub events to internal trigger types."""

    def test_pull_request_opened(self):
        assert map_event_to_trigger_type("pull_request", "opened") == TriggerType.WEBHOOK_OPENED

    def test_pull_request_synchronize(self):
        assert map_event_to_trigger_type("pull_request", "synchronize") == TriggerType.WEBHOOK_SYNCHRONIZE

    def test_pull_request_reopened(self):
        assert map_event_to_trigger_type("pull_request", "reopened") == TriggerType.WEBHOOK_REOPENED

    def test_pull_request_ready_for_review(self):
        assert map_event_to_trigger_type("pull_request", "ready_for_review") == TriggerType.WEBHOOK_READY

    def test_check_run_rerequested(self):
        assert map_event_to_trigger_type("check_run", "rerequested") == TriggerType.CHECK_RERUN

    def test_unhandled_event(self):
        assert map_event_to_trigger_type("issues", "opened") is None

    def test_unhandled_action(self):
        assert map_event_to_trigger_type("pull_request", "closed") is None


class TestShouldProcessPrEvent:
    """Tests for determining if PR event should trigger analysis."""

    def test_should_process_opened(self):
        payload = {"action": "opened", "pull_request": {"draft": False}}
        assert should_process_pr_event(payload) is True

    def test_should_process_synchronize(self):
        payload = {"action": "synchronize", "pull_request": {"draft": False}}
        assert should_process_pr_event(payload) is True

    def test_should_process_reopened(self):
        payload = {"action": "reopened", "pull_request": {"draft": False}}
        assert should_process_pr_event(payload) is True

    def test_should_process_ready_for_review(self):
        payload = {"action": "ready_for_review", "pull_request": {"draft": True}}
        assert should_process_pr_event(payload) is True

    def test_should_process_draft(self):
        """Draft PRs are now processed (filtering happens at repo level)."""
        payload = {"action": "opened", "pull_request": {"draft": True}}
        assert should_process_pr_event(payload) is True

    def test_should_not_process_closed(self):
        payload = {"action": "closed", "pull_request": {"draft": False}}
        assert should_process_pr_event(payload) is False

    def test_should_not_process_unknown_action(self):
        payload = {"action": "edited", "pull_request": {"draft": False}}
        assert should_process_pr_event(payload) is False
