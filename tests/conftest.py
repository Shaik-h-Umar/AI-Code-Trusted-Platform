"""Test configuration and fixtures for CodeTrust."""

from __future__ import annotations

from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from sqlalchemy.orm import Session


@pytest.fixture
def mock_db_session() -> MagicMock:
    """Create a mock database session for unit tests."""
    session = MagicMock(spec=Session)
    return session


@pytest.fixture
def sample_org_id() -> str:
    """Generate a sample organization UUID."""
    return str(uuid4())


@pytest.fixture
def sample_user_id() -> str:
    """Generate a sample user UUID."""
    return str(uuid4())
