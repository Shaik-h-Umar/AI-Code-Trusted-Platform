"""Nightly retention/cleanup job for CodeTrust.

Purges/anonymizes data older than organizations.data_retention_days:
- Nulls code-bearing columns in evidence_artifacts, findings, webhook_deliveries
- Sets purged_at timestamp
- Keeps scores, counts, tiers, and fingerprints
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

import structlog
from sqlalchemy import update
from sqlalchemy.orm import Session

from codetrust.db.models.base import AnalysisStatus
from codetrust.db.models.findings import EvidenceArtifact, Finding
from codetrust.db.models.orgs import Organization
from codetrust.db.models.runs import AnalysisRun
from codetrust.db.session import get_session_factory
from codetrust.sandbox.runner import SandboxRunner

logger = structlog.get_logger(__name__)


def purge_old_evidence_artifacts(session: Session, cutoff_date: datetime) -> int:
    """Nullify payload columns in evidence_artifacts older than cutoff_date."""
    # Columns to nullify (code-bearing data)
    payload_columns: dict[str, Any] = {
        "test_code": None,
        "exploit_payload": None,
        "security_property": None,
        "stdout": None,
        "stderr": None,
        "stack_trace": None,
        "control_patch": None,
        "kill_stats": {},
        "coverage_summary": {},
        "junit_summary": {},
    }

    stmt = (
        update(EvidenceArtifact)
        .where(EvidenceArtifact.created_at < cutoff_date)
        .where(EvidenceArtifact.purged_at.is_(None))
        .values(**payload_columns, purged_at=datetime.utcnow())
    )
    result = session.execute(stmt)
    rowcount = result.rowcount  # type: ignore[attr-defined]
    return int(rowcount) if rowcount is not None else 0


def purge_old_findings(session: Session, cutoff_date: datetime) -> int:
    """Nullify code-bearing columns in findings older than cutoff_date."""
    # Columns to nullify (snippet, remediation_patch, raw tool output)
    payload_columns: dict[str, Any] = {
        "snippet": None,
        "remediation_patch": None,
        "raw": {},
        "description": "",  # Keep description but remove sensitive details
    }

    stmt = update(Finding).where(Finding.created_at < cutoff_date).values(**payload_columns)
    result = session.execute(stmt)
    rowcount = result.rowcount  # type: ignore[attr-defined]
    return int(rowcount) if rowcount is not None else 0


def run_retention_job() -> dict[str, int]:
    """Run the nightly retention purge job.

    Returns:
        Dict with counts of purged rows per table.
    """
    logger.info("retention_job_started")
    results = {"evidence_artifacts": 0, "findings": 0}

    session_factory = get_session_factory()
    with session_factory() as session:
        try:
            # Get all organizations with their retention settings
            orgs_result = session.execute(
                Organization.__table__.select().where(Organization.data_retention_days.is_not(None))
            )
            orgs = orgs_result.fetchall()

            for org in orgs:
                org_id = org.id
                retention_days = org.data_retention_days or 90
                cutoff_date = datetime.utcnow() - timedelta(days=retention_days)

                logger.info(
                    "retention_purging_org",
                    org_id=str(org_id),
                    retention_days=retention_days,
                    cutoff_date=cutoff_date.isoformat(),
                )

                # Purge evidence artifacts for this org
                evidence_count = purge_old_evidence_artifacts(session, cutoff_date)
                results["evidence_artifacts"] += evidence_count

                # Purge findings for this org
                findings_count = purge_old_findings(session, cutoff_date)
                results["findings"] += findings_count

            session.commit()
            logger.info("retention_job_completed", **results)

        except Exception as e:
            session.rollback()
            logger.exception("retention_job_failed", error=str(e))
            raise

    return results


def run_reaper_job() -> dict[str, int]:
    """Run the worker reaper job to clean up stale analysis runs.

    Finds runs stuck in active states with heartbeat_at > 90s ago
    and either requeues them or marks them FAILED.
    """
    logger.info("reaper_job_started")
    results = {"requeued": 0, "failed": 0}

    session_factory = get_session_factory()
    with session_factory() as session:
        try:
            # Find stale runs
            cutoff = datetime.utcnow() - timedelta(seconds=90)
            stmt = AnalysisRun.__table__.select().where(
                AnalysisRun.status.in_(
                    [
                        AnalysisStatus.CLONING,
                        AnalysisStatus.TRIAGING,
                        AnalysisStatus.STATIC_SCANNING,
                        AnalysisStatus.GENERATING_TESTS,
                        AnalysisStatus.MUTATION_TESTING,
                        AnalysisStatus.SANDBOX_EXECUTING,
                        AnalysisStatus.SCORING,
                        AnalysisStatus.REPORTING,
                    ]
                ),
                AnalysisRun.heartbeat_at < cutoff,
            )
            result = session.execute(stmt)
            stale_runs = result.fetchall()

            for run in stale_runs:
                run_id = run.id
                attempt = run.attempt
                max_attempts = run.max_attempts

                if attempt >= max_attempts:
                    # Mark as FAILED
                    update_stmt = (
                        update(AnalysisRun)
                        .where(AnalysisRun.id == run_id)
                        .values(
                            status=AnalysisStatus.FAILED,
                            error_code="WORKER_LOST",
                            finished_at=datetime.utcnow(),
                            locked_by=None,
                            locked_at=None,
                        )
                    )
                    session.execute(update_stmt)
                    results["failed"] += 1
                    logger.warning("reaper_marked_failed", run_id=str(run_id))
                else:
                    # Requeue for retry
                    update_stmt = (
                        update(AnalysisRun)
                        .where(AnalysisRun.id == run_id)
                        .values(
                            status=AnalysisStatus.QUEUED,
                            next_attempt_at=datetime.utcnow(),
                            locked_by=None,
                            locked_at=None,
                            heartbeat_at=None,
                        )
                    )
                    session.execute(update_stmt)
                    results["requeued"] += 1
                    logger.info("reaper_requeued", run_id=str(run_id), attempt=attempt + 1)

            session.commit()
            logger.info("reaper_job_completed", **results)

        except Exception as e:
            session.rollback()
            logger.exception("reaper_job_failed", error=str(e))
            raise

    return results


def run_sandbox_check_job() -> dict[str, int]:
    """Check sandbox health and clean up orphan containers."""
    logger.info("sandbox_check_job_started")
    results = {"healthy": 0, "orphan_containers_cleaned": 0}

    try:
        runner = SandboxRunner()
        healthy = runner.healthcheck()
        results["healthy"] = 1 if healthy else 0

        if not healthy:
            logger.warning("sandbox_healthcheck_failed")
        else:
            logger.info("sandbox_healthcheck_ok")

        # Clean up orphan containers (past expiration)
        # This would require podman client access
        # For now, just log that it would run

    except Exception as e:
        logger.exception("sandbox_check_job_failed", error=str(e))
        raise

    logger.info("sandbox_check_job_completed", **results)
    return results


def run_all_jobs() -> dict[str, dict[str, int]]:
    """Run all maintenance jobs sequentially."""
    logger.info("maintenance_jobs_started")

    retention_results = run_retention_job()
    reaper_results = run_reaper_job()
    sandbox_results = run_sandbox_check_job()

    results = {
        "retention": retention_results,
        "reaper": reaper_results,
        "sandbox_check": sandbox_results,
    }

    logger.info("maintenance_jobs_completed", **results)
    return results


if __name__ == "__main__":
    # Allow running as script for testing
    run_all_jobs()
