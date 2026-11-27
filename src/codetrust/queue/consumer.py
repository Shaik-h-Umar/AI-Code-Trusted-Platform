"""PostgreSQL queue consumer using SELECT FOR UPDATE SKIP LOCKED for atomic job claiming."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

# Note: In production, we'd use asyncpg driver with async SQLAlchemy
# For now, we'll use sync engine with threadpool for the worker
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.orm.session import sessionmaker as SessionMakerType

from codetrust.config import get_settings
from codetrust.db.models.base import AnalysisStatus, AuditActorType, CheckConclusion
from codetrust.db.models.runs import AnalysisRun, AnalysisRunEvent
from codetrust.domain.audit import AuditService


class QueueConsumer:
    """Consumer that atomically claims jobs from the verification runs queue."""

    def __init__(
        self,
        worker_id: str,
        poll_interval_s: float = 2.0,
        batch_size: int = 1,
        lease_duration_s: int = 300,  # 5 minutes default lease
    ):
        self.worker_id = worker_id
        self.poll_interval_s = poll_interval_s
        self.batch_size = batch_size
        self.lease_duration_s = lease_duration_s
        self._running = False
        self._session_factory: SessionMakerType[Session] | None = None

    def _get_session_factory(self) -> SessionMakerType[Session]:
        if self._session_factory is None:
            settings = get_settings()
            engine = create_engine(
                settings.database_url.replace("postgresql+psycopg://", "postgresql+psycopg://"),
                pool_size=5,
                max_overflow=10,
                pool_pre_ping=True,
            )
            self._session_factory = sessionmaker(bind=engine, expire_on_commit=False)
        return self._session_factory

    def claim_next_run(self, session: Session) -> AnalysisRun | None:
        """
        Atomically claim the next queued run using SELECT FOR UPDATE SKIP LOCKED.

        Returns the claimed AnalysisRun with status transitioned to CLONING (first active state),
        or None if no work is available.
        """
        now = datetime.now(UTC)

        # Use raw SQL for the FOR UPDATE SKIP LOCKED pattern with CTE
        # This atomically selects and locks the row, preventing other workers from claiming it
        sql = text("""
            WITH claimed AS (
                SELECT id
                FROM analysis_runs
                WHERE status = 'QUEUED'
                  AND next_attempt_at <= :now
                ORDER BY next_attempt_at, queued_at
                FOR UPDATE SKIP LOCKED
                LIMIT 1
            )
            UPDATE analysis_runs
            SET
                status = 'CLONING',
                locked_by = :worker_id,
                locked_at = :now,
                heartbeat_at = :now,
                deadline_at = :deadline_at,
                attempt = attempt + 1,
                started_at = COALESCE(started_at, :now),
                updated_at = now()
            FROM claimed
            WHERE analysis_runs.id = claimed.id
            RETURNING analysis_runs.id
        """)

        result = session.execute(
            sql,
            {
                "now": now,
                "worker_id": self.worker_id,
                "deadline_at": now + timedelta(minutes=get_settings().run_deadline_min),
            },
        ).fetchone()

        if not result:
            return None

        run_id = result[0]

        # Fetch the full run object with relationships
        run = session.get(AnalysisRun, run_id)
        if run:
            # Emit audit log for the claim
            self._emit_claim_audit(session, run, now)

        return run

    def _emit_claim_audit(self, session: Session, run: AnalysisRun, claimed_at: datetime) -> None:
        """Emit structured audit log entry for run claim."""
        audit_service = AuditService(session)

        audit_service.log(
            action="run.claimed",
            actor_type=AuditActorType.WORKER,
            org_id=run.org_id,
            target_type="analysis_run",
            target_id=str(run.id),
            details={
                "worker_id": self.worker_id,
                "attempt": run.attempt,
                "max_attempts": run.max_attempts,
                "lease_duration_s": self.lease_duration_s,
                "previous_status": "QUEUED",
                "new_status": "CLONING",
            },
        )

    def release_run(
        self,
        session: Session,
        run: AnalysisRun,
        new_status: AnalysisStatus,
        *,
        error_code: str | None = None,
        error_detail: str | None = None,
        status_reason: str | None = None,
    ) -> None:
        """
        Release a run back to the queue or mark as terminal.

        If new_status is QUEUED, the run is requeued with incremented attempt.
        If new_status is terminal (FAILED, TIMED_OUT, etc.), the run is finalized.
        """
        now = datetime.now(UTC)
        from_status = run.status

        if new_status == AnalysisStatus.QUEUED:
            # Requeue with backoff
            backoff_seconds = min(60 * (2 ** (run.attempt - 1)), 3600)  # Exponential backoff, max 1 hour
            next_attempt = now + timedelta(seconds=backoff_seconds)

            run.status = AnalysisStatus.QUEUED
            run.locked_by = None
            run.locked_at = None
            run.heartbeat_at = None
            run.next_attempt_at = next_attempt
            run.status_reason = status_reason or f"Requeued after {from_status.value}"
            run.updated_at = now
        else:
            # Terminal status
            run.status = new_status
            run.locked_by = None
            run.locked_at = None
            run.heartbeat_at = None
            run.finished_at = now
            if run.started_at:
                run.duration_ms = int((now - run.started_at).total_seconds() * 1000)
            if error_code:
                run.error_code = error_code
            if error_detail:
                run.error_detail = error_detail[:4000] if error_detail else None  # Truncate to 4KB
            if status_reason:
                run.status_reason = status_reason
            run.updated_at = now

            # Update check_run conclusion if exists
            terminal_success = (
                AnalysisStatus.COMPLETED,
                AnalysisStatus.PARTIAL_COMPLETED,
            )
            if run.check_run_id and new_status in terminal_success:
                run.conclusion = CheckConclusion.SUCCESS
            elif run.check_run_id and new_status == AnalysisStatus.FAILED:
                run.conclusion = CheckConclusion.FAILURE
            elif run.check_run_id and new_status == AnalysisStatus.TIMED_OUT:
                run.conclusion = CheckConclusion.FAILURE  # GitHub uses FAILURE for timeouts too

        session.flush()

        # Emit audit log
        audit_service = AuditService(session)
        audit_service.log(
            action="run.released",
            actor_type=AuditActorType.WORKER,
            org_id=run.org_id,
            target_type="analysis_run",
            target_id=str(run.id),
            details={
                "worker_id": self.worker_id,
                "from_status": from_status.value,
                "to_status": new_status.value,
                "attempt": run.attempt,
                "error_code": error_code,
                "status_reason": status_reason,
            },
        )

    def update_heartbeat(self, session: Session, run: AnalysisRun) -> bool:
        """
        Update the run's heartbeat timestamp and extend lease.

        Returns True if the worker still owns the lease, False if lease was lost.
        """
        now = datetime.now(UTC)

        # Verify we still own the lease before updating
        result = session.execute(
            text("""
                UPDATE analysis_runs
                SET heartbeat_at = :now, deadline_at = :deadline, updated_at = now()
                WHERE id = :run_id AND locked_by = :worker_id
                RETURNING id
            """),
            {
                "now": now,
                "deadline": now + timedelta(minutes=get_settings().run_deadline_min),
                "run_id": run.id,
                "worker_id": self.worker_id,
            },
        ).fetchone()

        if result:
            run.heartbeat_at = now
            run.deadline_at = now + timedelta(minutes=get_settings().run_deadline_min)
            return True
        return False

    def advance_phase(self, session: Session, run: AnalysisRun, new_phase: AnalysisStatus) -> None:
        """Advance the run to the next processing phase."""
        from_status = run.status
        run.status = new_phase
        run.heartbeat_at = datetime.now(UTC)
        run.updated_at = datetime.now(UTC)
        session.flush()

        # Emit audit event
        event = AnalysisRunEvent(
            analysis_run_id=run.id,
            from_status=from_status,
            to_status=new_phase,
            worker_id=self.worker_id,
            detail={"phase_transition": True},
        )
        session.add(event)


class StuckJobReaper:
    """Background reaper that detects and recovers stuck jobs with expired leases."""

    def __init__(
        self,
        check_interval_s: int = 30,
        max_attempts: int = 3,
    ):
        self.check_interval_s = check_interval_s
        self.max_attempts = max_attempts
        self._running = False
        self._session_factory: SessionMakerType[Session] | None = None

    def _get_session_factory(self) -> SessionMakerType[Session]:
        if self._session_factory is None:
            settings = get_settings()
            engine = create_engine(
                settings.database_url,
                pool_size=5,
                max_overflow=10,
                pool_pre_ping=True,
            )
            self._session_factory = sessionmaker(bind=engine, expire_on_commit=False)
        return self._session_factory

    def scan_and_recover(self, session: Session) -> list[dict[str, Any]]:
        """
        Scan for runs in active states with expired leases and recover them.

        Returns list of recovery actions taken.
        """
        now = datetime.now(UTC)
        actions = []

        # Find stuck runs: active status but heartbeat_at < now (lease expired)
        # Also include runs where deadline_at has passed
        stuck_runs = session.execute(
            text("""
                SELECT id, org_id, status, attempt, max_attempts, locked_by, heartbeat_at, deadline_at
                FROM analysis_runs
                WHERE status IN (
                    'CLONING','TRIAGING','STATIC_SCANNING','GENERATING_TESTS',
                    'MUTATION_TESTING','SANDBOX_EXECUTING','SCORING','REPORTING'
                )
                AND (
                    (heartbeat_at IS NOT NULL AND heartbeat_at < :now)
                    OR (deadline_at IS NOT NULL AND deadline_at < :now)
                )
                FOR UPDATE SKIP LOCKED
            """),
            {"now": now},
        ).fetchall()

        for row in stuck_runs:
            run_id, org_id, status, attempt, max_attempts, locked_by, heartbeat_at, deadline_at = row

            # Double-check with ORM to get full object
            run = session.get(AnalysisRun, run_id)
            if not run:
                continue

            audit_service = AuditService(session)

            if attempt >= max_attempts:
                # Max attempts exceeded - mark as FAILED
                run.status = AnalysisStatus.FAILED
                run.locked_by = None
                run.locked_at = None
                run.heartbeat_at = None
                run.finished_at = now
                if run.started_at:
                    run.duration_ms = int((now - run.started_at).total_seconds() * 1000)
                run.error_code = "LEASE_EXHAUSTED"
                run.error_detail = f"Lease expired after {max_attempts} attempts (last worker: {locked_by})"
                run.status_reason = "Max retry attempts exceeded due to lease expiration"
                run.conclusion = CheckConclusion.FAILURE
                run.updated_at = now

                actions.append(
                    {
                        "run_id": str(run_id),
                        "action": "failed_max_attempts",
                        "attempt": attempt,
                        "max_attempts": max_attempts,
                    }
                )

                audit_service.log(
                    action="run.lease_exhausted",
                    actor_type=AuditActorType.WORKER,
                    org_id=org_id,
                    target_type="analysis_run",
                    target_id=str(run_id),
                    details={
                        "previous_worker": locked_by,
                        "attempt": attempt,
                        "max_attempts": max_attempts,
                        "last_heartbeat": heartbeat_at.isoformat() if heartbeat_at else None,
                        "deadline": deadline_at.isoformat() if deadline_at else None,
                        "previous_status": status,
                    },
                )
            else:
                # Requeue for retry
                backoff_seconds = min(60 * (2**attempt), 3600)
                next_attempt = now + timedelta(seconds=backoff_seconds)

                run.status = AnalysisStatus.QUEUED
                run.locked_by = None
                run.locked_at = None
                run.heartbeat_at = None
                run.next_attempt_at = next_attempt
                run.status_reason = f"Requeued after lease expiration (was {status}, worker: {locked_by})"
                run.updated_at = now

                actions.append(
                    {
                        "run_id": str(run_id),
                        "action": "requeued",
                        "attempt": attempt,
                        "next_attempt_at": next_attempt.isoformat(),
                    }
                )

                audit_service.log(
                    action="run.lease_recovered",
                    actor_type=AuditActorType.WORKER,
                    org_id=org_id,
                    target_type="analysis_run",
                    target_id=str(run_id),
                    details={
                        "previous_worker": locked_by,
                        "attempt": attempt,
                        "max_attempts": max_attempts,
                        "last_heartbeat": heartbeat_at.isoformat() if heartbeat_at else None,
                        "deadline": deadline_at.isoformat() if deadline_at else None,
                        "previous_status": status,
                        "backoff_seconds": backoff_seconds,
                    },
                )

        if actions:
            session.commit()

        return actions


# Convenience function for worker main loop
def create_consumer(worker_id: str | None = None) -> QueueConsumer:
    """Create a QueueConsumer with settings from config."""
    settings = get_settings()
    return QueueConsumer(
        worker_id=worker_id or settings.worker_id,
        poll_interval_s=settings.worker_poll_interval_s,
        batch_size=settings.worker_concurrency,
        lease_duration_s=settings.run_deadline_min * 60,
    )


def create_reaper() -> StuckJobReaper:
    """Create a StuckJobReaper with default settings."""
    return StuckJobReaper(
        check_interval_s=30,
        max_attempts=3,  # Could be made configurable
    )
