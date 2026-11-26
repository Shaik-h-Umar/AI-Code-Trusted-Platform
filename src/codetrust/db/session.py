"""Database session management for CodeTrust."""

from collections.abc import Generator
from contextlib import contextmanager
from contextvars import ContextVar
from uuid import UUID

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from codetrust.config import get_settings

_engine: Engine | None = None
_session_factory: sessionmaker[Session] | None = None

# Context variable for current tenant (org_id) - used for RLS
_current_org_id: ContextVar[UUID | None] = ContextVar("current_org_id", default=None)


def get_engine() -> Engine:
    """Get or create the SQLAlchemy engine."""
    global _engine
    if _engine is None:
        settings = get_settings()
        _engine = create_engine(
            settings.database_url,
            pool_size=10,
            max_overflow=20,
            pool_pre_ping=True,
            pool_recycle=3600,
        )
    return _engine


def get_session_factory() -> sessionmaker[Session]:
    """Get or create the session factory."""
    global _session_factory
    if _session_factory is None:
        _session_factory = sessionmaker(
            bind=get_engine(),
            expire_on_commit=False,
            autoflush=False,
        )
    return _session_factory


def set_current_org_id(org_id: UUID | None) -> None:
    """Set the current organization ID for RLS policies."""
    _current_org_id.set(org_id)


def get_current_org_id() -> UUID | None:
    """Get the current organization ID."""
    return _current_org_id.get()


@contextmanager
def set_tenant_context(org_id: UUID) -> Generator[None, None, None]:
    """Context manager to set tenant context for RLS.

    Sets app.current_org_id session variable for the duration of the context.
    This is used by PostgreSQL RLS policies to filter rows by organization.
    """
    token = _current_org_id.set(org_id)
    try:
        yield
    finally:
        _current_org_id.reset(token)


@contextmanager
def get_db() -> Generator[Session, None, None]:
    """Context manager for database sessions with automatic tenant context."""
    session = get_session_factory()()
    org_id = _current_org_id.get()
    try:
        if org_id is not None:
            # Set the tenant context for RLS policies
            session.execute(text("SET LOCAL app.current_org_id = :org_id"), {"org_id": str(org_id)})
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


@contextmanager
def get_db_with_tenant(org_id: UUID) -> Generator[Session, None, None]:
    """Context manager for database sessions with explicit tenant context.

    Use this when you need to override the current tenant context.
    """
    session = get_session_factory()()
    try:
        session.execute(text("SET LOCAL app.current_org_id = :org_id"), {"org_id": str(org_id)})
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def init_db() -> None:
    """Initialize database connection (called at startup)."""
    get_engine()


def close_db() -> None:
    """Close database connections (called at shutdown)."""
    global _engine, _session_factory
    if _engine:
        _engine.dispose()
        _engine = None
        _session_factory = None
