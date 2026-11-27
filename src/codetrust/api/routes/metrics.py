"""Prometheus metrics endpoint for CodeTrust."""

from __future__ import annotations

from fastapi import APIRouter, Response

from codetrust.observability.metrics import get_metrics, get_metrics_content_type

router = APIRouter(prefix="/metrics", tags=["metrics"])


@router.get("", summary="Prometheus metrics")
async def metrics() -> Response:
    """Expose Prometheus metrics in text format.

    This endpoint is intended for internal monitoring only.
    Should be bound to 127.0.0.1 or internal network only.
    """
    return Response(content=get_metrics(), media_type=get_metrics_content_type())
