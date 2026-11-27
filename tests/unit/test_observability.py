"""Unit tests for observability module."""

from __future__ import annotations

from codetrust.observability import configure_logging, get_logger
from codetrust.observability.logging import bind_run_context, clear_run_context
from codetrust.observability.metrics import (
    get_metrics,
    get_metrics_content_type,
    init_metrics,
)


class TestMetrics:
    """Tests for Prometheus metrics."""

    def test_get_metrics_returns_bytes(self) -> None:
        """Test that get_metrics returns bytes."""
        metrics = get_metrics()
        assert isinstance(metrics, bytes)
        assert len(metrics) > 0

    def test_get_metrics_contains_expected_names(self) -> None:
        """Test that metrics contain expected metric names."""
        metrics = get_metrics().decode("utf-8")
        assert "codetrust_runs_total" in metrics
        assert "codetrust_run_duration_seconds" in metrics
        assert "codetrust_queue_depth" in metrics
        assert "codetrust_llm_cost_usd_total" in metrics
        assert "codetrust_llm_calls_total" in metrics
        assert "codetrust_llm_latency_seconds" in metrics
        assert "codetrust_sandbox_outcomes_total" in metrics
        assert "codetrust_sandbox_duration_seconds" in metrics
        assert "codetrust_webhook_total" in metrics
        assert "codetrust_trust_score" in metrics
        assert "codetrust_trust_score_components" in metrics
        assert "codetrust_findings_total" in metrics
        assert "codetrust_db_pool_size" in metrics
        assert "codetrust_db_pool_checked_out" in metrics

    def test_get_metrics_content_type(self) -> None:
        """Test that content type is correct for Prometheus."""
        content_type = get_metrics_content_type()
        assert content_type == "text/plain; version=0.0.4; charset=utf-8"


class TestLogging:
    """Tests for structured logging."""

    def test_configure_logging_runs_without_error(self) -> None:
        """Test that configure_logging runs without error."""
        configure_logging()
        # Should not raise

    def test_get_logger_returns_bound_logger(self) -> None:
        """Test that get_logger returns a bound logger."""
        logger = get_logger("test")
        assert logger is not None
        # Should be able to call log methods
        logger.info("test message", key="value")

    def test_bind_run_context(self) -> None:
        """Test binding run context to logger."""
        logger = get_logger("test")
        bound = bind_run_context(logger, run_id="test-run-123", pr_id=42)
        assert bound is not None
        # Should have context bound
        assert hasattr(bound, "_context")

    def test_clear_run_context(self) -> None:
        """Test clearing run context."""
        # Should not raise
        clear_run_context()


class TestMetricsInitialization:
    """Tests for metrics initialization."""

    def test_init_metrics(self) -> None:
        """Test that init_metrics runs without error."""
        init_metrics()  # Should not raise
