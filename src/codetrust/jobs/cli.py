"""CLI entry point for CodeTrust maintenance jobs."""

from __future__ import annotations

import sys

import click
import structlog

from codetrust.jobs.retention import (
    run_all_jobs,
    run_reaper_job,
    run_retention_job,
    run_sandbox_check_job,
)
from codetrust.observability.logging import configure_logging

configure_logging()

logger = structlog.get_logger(__name__)


@click.group()
def cli() -> None:
    """CodeTrust maintenance jobs CLI."""
    pass


@cli.command()
def retention() -> None:
    """Run the nightly retention purge job."""
    logger.info("cli_retention_started")
    try:
        results = run_retention_job()
        logger.info("cli_retention_completed", **results)
        for table, count in results.items():
            click.echo(f"  {table}: {count} rows purged")
    except Exception as e:
        logger.exception("cli_retention_failed", error=str(e))
        sys.exit(1)


@cli.command()
def reap() -> None:
    """Run the worker reaper job to clean up stale runs."""
    logger.info("cli_reaper_started")
    try:
        results = run_reaper_job()
        logger.info("cli_reaper_completed", **results)
        for action, count in results.items():
            click.echo(f"  {action}: {count}")
    except Exception as e:
        logger.exception("cli_reaper_failed", error=str(e))
        sys.exit(1)


@cli.command()
def check_sandbox() -> None:
    """Check sandbox health and clean up orphan containers."""
    logger.info("cli_sandbox_check_started")
    try:
        results = run_sandbox_check_job()
        logger.info("cli_sandbox_check_completed", **results)
        for key, value in results.items():
            click.echo(f"  {key}: {value}")
    except Exception as e:
        logger.exception("cli_sandbox_check_failed", error=str(e))
        sys.exit(1)


@cli.command()
def all() -> None:
    """Run all maintenance jobs sequentially."""
    logger.info("cli_all_jobs_started")
    try:
        results = run_all_jobs()
        logger.info("cli_all_jobs_completed", **results)
        for job_name, job_results in results.items():
            click.echo(f"\n{job_name}:")
            for key, value in job_results.items():
                click.echo(f"  {key}: {value}")
    except Exception as e:
        logger.exception("cli_all_jobs_failed", error=str(e))
        sys.exit(1)


if __name__ == "__main__":
    cli()
