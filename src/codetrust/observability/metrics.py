"""Prometheus metrics for CodeTrust."""

from __future__ import annotations

from prometheus_client import Counter, Gauge, Histogram, generate_latest
from prometheus_client.core import CollectorRegistry

# Create a custom registry to avoid conflicts with other apps
REGISTRY = CollectorRegistry()

# ---- Run metrics ----
RUNS_TOTAL = Counter(
    "codetrust_runs_total",
    "Total number of analysis runs by status and tier",
    ["status", "tier"],
    registry=REGISTRY,
)

RUN_DURATION_SECONDS = Histogram(
    "codetrust_run_duration_seconds",
    "Duration of analysis runs in seconds",
    ["status"],
    buckets=(30, 60, 120, 180, 240, 300, 420, 600, 1200),
    registry=REGISTRY,
)

# ---- Queue metrics ----
QUEUE_DEPTH = Gauge(
    "codetrust_queue_depth",
    "Current number of queued analysis runs",
    registry=REGISTRY,
)

# ---- LLM metrics ----
LLM_COST_USD_TOTAL = Counter(
    "codetrust_llm_cost_usd_total",
    "Total LLM API cost in USD by purpose",
    ["purpose", "provider", "model"],
    registry=REGISTRY,
)

LLM_CALLS_TOTAL = Counter(
    "codetrust_llm_calls_total",
    "Total number of LLM API calls by status and purpose",
    ["status", "purpose", "provider"],
    registry=REGISTRY,
)

LLM_LATENCY_SECONDS = Histogram(
    "codetrust_llm_latency_seconds",
    "LLM API call latency in seconds",
    ["purpose", "provider"],
    buckets=(0.1, 0.5, 1, 2, 5, 10, 20, 45),
    registry=REGISTRY,
)

# ---- Sandbox metrics ----
SANDBOX_OUTCOMES_TOTAL = Counter(
    "codetrust_sandbox_outcomes_total",
    "Total number of sandbox executions by outcome",
    ["outcome", "op"],
    registry=REGISTRY,
)

SANDBOX_DURATION_SECONDS = Histogram(
    "codetrust_sandbox_duration_seconds",
    "Sandbox execution duration in seconds",
    ["op", "outcome"],
    buckets=(5, 10, 30, 60, 120, 240, 300, 420),
    registry=REGISTRY,
)

# ---- Webhook metrics ----
WEBHOOK_TOTAL = Counter(
    "codetrust_webhook_total",
    "Total number of webhook deliveries by event and result",
    ["event", "result"],
    registry=REGISTRY,
)

# ---- Trust Score metrics ----
TRUST_SCORE = Gauge(
    "codetrust_trust_score",
    "Current trust score by repository",
    ["repository", "org"],
    registry=REGISTRY,
)

TRUST_SCORE_COMPONENTS = Gauge(
    "codetrust_trust_score_components",
    "Trust score dimension components",
    ["repository", "org", "dimension"],
    registry=REGISTRY,
)

# ---- Finding metrics ----
FINDINGS_TOTAL = Counter(
    "codetrust_findings_total",
    "Total findings by severity and confidence tier",
    ["severity", "tier", "repository"],
    registry=REGISTRY,
)

# ---- Database metrics ----
DB_POOL_SIZE = Gauge(
    "codetrust_db_pool_size",
    "Current database connection pool size",
    registry=REGISTRY,
)

DB_POOL_CHECKED_OUT = Gauge(
    "codetrust_db_pool_checked_out",
    "Current database connections checked out",
    registry=REGISTRY,
)


def init_metrics() -> None:
    """Initialize metrics (called on app startup)."""
    # Metrics are automatically registered when imported
    pass


def get_metrics() -> bytes:
    """Get Prometheus metrics in text format."""
    return generate_latest(REGISTRY)


def get_metrics_content_type() -> str:
    """Get the content type for Prometheus metrics."""
    return "text/plain; version=0.0.4; charset=utf-8"


# For backward compatibility
METRICS = REGISTRY
