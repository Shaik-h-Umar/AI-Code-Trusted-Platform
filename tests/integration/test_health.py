"""Integration tests for health and readiness endpoints."""

from __future__ import annotations

from collections.abc import Generator
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from codetrust.api.deps import get_db
from codetrust.api.main import create_app


def mock_db_session_success() -> Generator[Session, None, None]:
    """Mock database session that succeeds."""
    mock_session = MagicMock(spec=Session)
    mock_session.execute.return_value = None
    yield mock_session


def mock_db_session_failure() -> Generator[Session, None, None]:
    """Mock database session that fails."""
    mock_session = MagicMock(spec=Session)
    mock_session.execute.side_effect = Exception("Connection refused")
    yield mock_session


@pytest.fixture
def client() -> TestClient:
    """Create a test client for the FastAPI app."""
    app = create_app()
    return TestClient(app)


@pytest.fixture
def client_with_db_success() -> TestClient:
    """Create a test client with successful DB mock."""
    app = create_app()
    app.dependency_overrides[get_db] = mock_db_session_success
    client = TestClient(app)
    yield client
    app.dependency_overrides.clear()


@pytest.fixture
def client_with_db_failure() -> TestClient:
    """Create a test client with failing DB mock."""
    app = create_app()
    app.dependency_overrides[get_db] = mock_db_session_failure
    client = TestClient(app)
    yield client
    app.dependency_overrides.clear()


class TestHealthEndpoints:
    """Tests for health and readiness endpoints."""

    def test_healthz(self, client):
        """Test liveness probe endpoint."""
        response = client.get("/health/healthz")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "ok"
        assert "version" in data
        assert data["service"] == "codetrust-api"

    def test_livez(self, client):
        """Test extended liveness probe endpoint."""
        response = client.get("/health/livez")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "ok"
        assert "version" in data
        assert "service" in data
        assert "python_version" in data
        assert "pid" in data
        assert "environment" in data

    def test_startup(self, client):
        """Test startup probe endpoint."""
        response = client.get("/health/startup")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "started"

    def test_readyz_success(self, client_with_db_success):
        """Test readiness probe with healthy database."""
        response = client_with_db_success.get("/health/readyz")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "ready"
        assert "checks" in data
        assert data["checks"]["database"]["status"] == "ok"

    def test_readyz_failure(self, client_with_db_failure):
        """Test readiness probe with unhealthy database."""
        response = client_with_db_failure.get("/health/readyz")
        assert response.status_code == 503
        data = response.json()
        assert data["detail"]["status"] == "not ready"
        assert data["detail"]["checks"]["database"]["status"] == "fail"
