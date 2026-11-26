"""Health and readiness routes for CodeTrust API."""

from __future__ import annotations

import os
import sys
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import text
from sqlalchemy.orm import Session

from codetrust.api.deps import get_db
from codetrust.config import get_settings

router = APIRouter(prefix="/health", tags=["health"])


@router.get("/healthz", summary="Liveness probe")
async def healthz() -> dict[str, Any]:
    """Liveness probe - returns OK if the process is running.

    This endpoint should return quickly without any external dependencies.
    Used by container orchestrators to determine if the process is alive.
    """
    settings = get_settings()
    return {
        "status": "ok",
        "version": settings.app_version,
        "service": "codetrust-api",
    }


@router.get("/readyz", summary="Readiness probe")
async def readyz(db: Session = Depends(get_db)) -> dict[str, Any]:  # noqa: B008
    """Readiness probe - returns OK if the service can handle requests.

    Checks database connectivity and any other critical dependencies.
    Returns 503 if any check fails.
    """
    checks: dict[str, Any] = {}
    overall_ready = True

    # Check database connectivity
    try:
        db.execute(text("SELECT 1"))
        checks["database"] = {"status": "ok", "latency_ms": 0}
    except Exception as e:
        checks["database"] = {"status": "fail", "error": str(e)}
        overall_ready = False

    # Check database migrations are up to date (optional, can be enabled)
    # This would require alembic API access

    if not overall_ready:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"status": "not ready", "checks": checks},
        )

    return {"status": "ready", "checks": checks}


@router.get("/livez", summary="Extended liveness probe")
async def livez() -> dict[str, Any]:
    """Extended liveness probe with basic system info.

    Includes more details than /healthz but still no external dependencies.
    """
    settings = get_settings()
    return {
        "status": "ok",
        "version": settings.app_version,
        "service": "codetrust-api",
        "python_version": f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}",
        "pid": os.getpid(),
        "environment": settings.environment,
    }


@router.get("/startup", summary="Startup probe")
async def startup() -> dict[str, Any]:
    """Startup probe - used by Kubernetes to determine when to start sending traffic.

    Returns 200 once the application has completed initialization.
    """
    # This is a simple check - if we can respond, startup is complete
    return {"status": "started"}
