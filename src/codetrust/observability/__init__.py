"""Observability module for CodeTrust.

Provides:
- Prometheus metrics endpoint
- Structured JSON logging with run_id correlation
- Retention/cleanup jobs
"""

from __future__ import annotations

from .logging import configure_logging, get_logger
from .metrics import METRICS, init_metrics

__all__ = [
    "METRICS",
    "configure_logging",
    "get_logger",
    "init_metrics",
]
