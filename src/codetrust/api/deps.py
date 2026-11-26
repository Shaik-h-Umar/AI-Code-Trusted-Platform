"""FastAPI dependencies for CodeTrust API."""

from __future__ import annotations

from collections.abc import Generator
from typing import Annotated

from fastapi import Depends
from sqlalchemy.orm import Session

from codetrust.db.session import get_db as get_db_session


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency for database sessions.

    Yields a SQLAlchemy session with automatic tenant context
    based on the current request's organization.
    """
    with get_db_session() as session:
        yield session


# Type alias for dependency injection
DbSession = Annotated[Session, Depends(get_db)]
