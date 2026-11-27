"""Worker process entry point for CodeTrust.

Wires together the queue consumer, lease heartbeats, stuck-job reaper,
and GitHub Check Run reporter around a clean analyzer interface.
"""

from __future__ import annotations

import asyncio
import signal
from contextlib import suppress
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID

import structlog
import uvloop
from sqlalchemy.orm import Session

from codetrust.config import get_settings
from codetrust.db.models.base import AnalysisStatus, CheckConclusion
from codetrust.db.models.github import GitHubInstallation, PullRequest, Repository
from codetrust.db.models.runs import AnalysisRun
from codetrust.db.session import close_db, get_session_factory, init_db
from codetrust.github.client import CheckRunOutput, CheckRunUpdate, close_github_client, get_github_client
from codetrust.queue.consumer import create_consumer, create_reaper
from codetrust.sandbox.runner import SandboxRunner
from codetrust.worker.pipeline import PipelineResult, execute_verification_pipeline

logger = structlog.get_logger(__name__)


@dataclass(slots=True)
class PhaseContext:
    """Context passed to phase functions."""

    session: Session
    run: AnalysisRun
    installation_id: int
    owner: str
    repo_name: str
    pr: PullRequest


class Worker:
    """Main worker orchestrating queue consumption, heartbeats, reaper, and check runs."""

    def __init__(
        self,
        worker_id: str | None = None,
        poll_interval_s: float | None = None,
        concurrency: int | None = None,
        reaper_interval_s: int = 30,
    ):
        settings = get_settings()
        self.worker_id = worker_id or settings.worker_id
        self.poll_interval_s = poll_interval_s or settings.worker_poll_interval_s
        self.concurrency = concurrency or settings.worker_concurrency
        self.reaper_interval_s = reaper_interval_s
        self.workspace_root = Path(settings.workspace_root)

        self._consumer = create_consumer(self.worker_id)
        self._reaper = create_reaper()
        self._reaper.check_interval_s = reaper_interval_s
        self._github_client = get_github_client()
        self._sandbox_runner: SandboxRunner | None = None
        self._running = False
        self._tasks: list[asyncio.Task[None]] = []
        self._current_run: AnalysisRun | None = None
        self._heartbeat_task: asyncio.Task[None] | None = None
        self._shutdown_event = asyncio.Event()

    @property
    def sandbox_runner(self) -> SandboxRunner:
        """Lazy-initialize sandbox runner."""
        if self._sandbox_runner is None:
            self._sandbox_runner = SandboxRunner()
        return self._sandbox_runner

    async def start(self) -> None:
        """Start the worker."""
        logger.info("worker_starting", worker_id=self.worker_id)
        init_db()
        self._running = True

        # Start reaper task
        self._tasks.append(asyncio.create_task(self._reaper_loop()))

        # Start main poll loop
        self._tasks.append(asyncio.create_task(self._poll_loop()))

        # Wait for shutdown
        await self._shutdown_event.wait()

    async def stop(self) -> None:
        """Stop the worker gracefully."""
        logger.info("worker_stopping", worker_id=self.worker_id)
        self._running = False
        self._shutdown_event.set()

        # Cancel heartbeat if running
        if self._heartbeat_task:
            self._heartbeat_task.cancel()
            with suppress(asyncio.CancelledError):
                await self._heartbeat_task

        # Cancel all tasks
        for task in self._tasks:
            task.cancel()

        # Wait for tasks to complete
        if self._tasks:
            await asyncio.gather(*self._tasks, return_exceptions=True)

        # Release current run if any
        if self._current_run:
            await self._release_current_run(AnalysisStatus.QUEUED, status_reason="Worker shutdown")

        await close_github_client()
        close_db()
        logger.info("worker_stopped", worker_id=self.worker_id)

    async def _poll_loop(self) -> None:
        """Main polling loop for claiming and processing runs."""
        session_factory = get_session_factory()

        while self._running:
            try:
                # Check if we can take more work (concurrency limit)
                if self._current_run is not None and self.concurrency <= 1:
                    await asyncio.sleep(self.poll_interval_s)
                    continue

                with session_factory() as session:
                    run = self._consumer.claim_next_run(session)
                    if run:
                        session.commit()
                        # Process the run asynchronously
                        self._tasks.append(asyncio.create_task(self._process_run(run)))
                    else:
                        session.rollback()

            except Exception as e:
                logger.error("poll_loop_error", error=str(e), worker_id=self.worker_id)
                await asyncio.sleep(self.poll_interval_s)

            await asyncio.sleep(self.poll_interval_s)

    async def _process_run(self, run: AnalysisRun) -> None:
        """Process a claimed run through all phases."""
        self._current_run = run
        session_factory = get_session_factory()

        try:
            logger.info("run_started", run_id=str(run.id), worker_id=self.worker_id)

            # Start heartbeat for this run
            self._heartbeat_task = asyncio.create_task(self._heartbeat_loop(run.id))

            # Get repository and PR info for GitHub API
            with session_factory() as session:
                session.refresh(run)
                repo = session.get(Repository, run.repository_id)
                pr = session.get(PullRequest, run.pull_request_id)

                if not repo or not pr:
                    logger.error("run_missing_repo_or_pr", run_id=str(run.id))
                    await self._release_current_run(AnalysisStatus.FAILED, error_code="MISSING_REPO_PR")
                    return

                installation_id = self._get_installation_id(session, repo)
                if not installation_id:
                    logger.error("run_missing_installation", run_id=str(run.id), repo_id=str(repo.id))
                    await self._release_current_run(AnalysisStatus.FAILED, error_code="MISSING_INSTALLATION")
                    return

                owner, repo_name = repo.full_name.split("/", 1)

                # Ensure check run exists and update to in_progress
                await self._ensure_check_run_in_progress(
                    installation_id, owner, repo_name, run, pr.latest_head_sha
                )

                # Advance through phases
                await self._run_analysis_phases(
                    session=session,
                    run=run,
                    installation_id=installation_id,
                    owner=owner,
                    repo_name=repo_name,
                    pr=pr,
                )

            # If we get here, run completed successfully
            await self._complete_run(run, installation_id, owner, repo_name)

        except asyncio.CancelledError:
            logger.info("run_cancelled", run_id=str(run.id))
            await self._release_current_run(AnalysisStatus.QUEUED, status_reason="Worker cancelled")
        except Exception as e:
            logger.exception("run_failed", run_id=str(run.id), error=str(e))
            await self._release_current_run(
                AnalysisStatus.FAILED,
                error_code="EXECUTION_ERROR",
                error_detail=str(e),
            )
        finally:
            if self._heartbeat_task:
                self._heartbeat_task.cancel()
                with suppress(asyncio.CancelledError):
                    await self._heartbeat_task
            self._heartbeat_task = None
            self._current_run = None

    async def _ensure_check_run_in_progress(
        self,
        installation_id: int,
        owner: str,
        repo_name: str,
        run: AnalysisRun,
        head_sha: str,
    ) -> None:
        """Ensure check run exists and set to in_progress."""
        if run.check_run_id:
            # Update existing check run
            await self._github_client.set_in_progress(
                installation_id=installation_id,
                owner=owner,
                repo=repo_name,
                check_run_id=run.check_run_id,
            )
        else:
            # Create new check run
            check_run_id = await self._github_client.set_queued(
                installation_id=installation_id,
                owner=owner,
                repo=repo_name,
                head_sha=head_sha,
            )
            run.check_run_id = check_run_id
            # Update in DB
            session_factory = get_session_factory()
            with session_factory() as session:
                db_run = session.get(AnalysisRun, run.id)
                if db_run:
                    db_run.check_run_id = check_run_id
                    session.commit()

            # Now set to in_progress
            await self._github_client.set_in_progress(
                installation_id=installation_id,
                owner=owner,
                repo=repo_name,
                check_run_id=check_run_id,
            )

    async def _run_analysis_phases(
        self,
        *,
        session: Session,
        run: AnalysisRun,
        installation_id: int,
        owner: str,
        repo_name: str,
        pr: PullRequest,
    ) -> None:
        """Run all analysis phases using the verification pipeline."""
        logger.info("run_pipeline_start", run_id=str(run.id), worker_id=self.worker_id)

        extra_data = run.extra_data or {}
        workspace_path_str = extra_data.get("workspace_path")
        changed_files = extra_data.get("changed_files", [])
        head_sha = extra_data.get("head_sha", pr.latest_head_sha)
        base_sha = extra_data.get("base_sha", pr.base_sha or "")

        if not workspace_path_str:
            raise RuntimeError("Missing workspace_path from cloning phase")

        workspace_path = Path(workspace_path_str)

        # Execute the verification pipeline
        pipeline_result: PipelineResult = await execute_verification_pipeline(
            session=session,
            run_id=run.id,
            installation_id=installation_id,
            owner=owner,
            repo_name=repo_name,
            pr_id=pr.id,
            head_sha=head_sha,
            base_sha=base_sha,
            workspace_path=workspace_path,
            changed_files=changed_files,
            extra_data=extra_data,
            github_client=self._github_client,
            check_run_id=run.check_run_id,
        )

        # Update run with trust score results
        session_factory = get_session_factory()
        with session_factory() as db_session:
            db_run = db_session.get(AnalysisRun, run.id)
            if db_run:
                tsr = pipeline_result.trust_score_result
                db_run.trust_score = tsr.trust_score
                db_run.confidence_margin = tsr.confidence_margin
                db_run.score_lower = tsr.score_lower
                db_run.score_upper = tsr.score_upper
                db_run.verified_count = tsr.verified_count
                db_run.high_count = tsr.high_count
                db_run.medium_count = tsr.medium_count
                db_run.low_count = tsr.low_count

                # Store dimension scores
                for dim_key, dim_score in tsr.dimensions.items():
                    score_attr = f"{dim_key.lower()}_score"
                    cov_attr = f"{dim_key.lower()}_coverage"
                    state_attr = f"{dim_key.lower()}_state"
                    setattr(db_run, score_attr, dim_score.score)
                    setattr(db_run, cov_attr, dim_score.coverage)
                    setattr(db_run, state_attr, dim_score.state.value)

                db_run.conclusion = CheckConclusion(pipeline_result.conclusion.upper())
                db_session.commit()

        # Update check run with final output including annotations
        if run.check_run_id:
            output = CheckRunOutput(
                title=pipeline_result.check_run_output_title,
                summary=pipeline_result.check_run_output_summary,
                text=pipeline_result.check_run_output_text,
                annotations=[a.__dict__ for a in pipeline_result.annotations],
            )
            await self._github_client.set_completed(
                installation_id=installation_id,
                owner=owner,
                repo=repo_name,
                check_run_id=run.check_run_id,
                conclusion=pipeline_result.conclusion,
                output=output,
            )

        logger.info(
            "run_pipeline_complete",
            run_id=str(run.id),
            trust_score=pipeline_result.trust_score_result.trust_score,
            conclusion=pipeline_result.conclusion,
        )

    async def _update_check_run_phase(
        self,
        installation_id: int,
        owner: str,
        repo_name: str,
        check_run_id: int | None,
        phase: AnalysisStatus,
    ) -> None:
        """Update check run output with current phase."""
        if not check_run_id:
            return

        phase_descriptions = {
            AnalysisStatus.CLONING: "Cloning repository...",
            AnalysisStatus.TRIAGING: "Triaging changes...",
            AnalysisStatus.STATIC_SCANNING: "Running static analysis...",
            AnalysisStatus.GENERATING_TESTS: "Generating verification tests...",
            AnalysisStatus.MUTATION_TESTING: "Running mutation tests...",
            AnalysisStatus.SANDBOX_EXECUTING: "Executing tests in sandbox...",
            AnalysisStatus.SCORING: "Computing trust score...",
            AnalysisStatus.REPORTING: "Preparing report...",
        }

        await self._github_client.update_check_run(
            installation_id=installation_id,
            owner=owner,
            repo=repo_name,
            check_run_id=check_run_id,
            update=CheckRunUpdate(
                title=f"CodeTrust Analysis - {phase.value}",
                summary=phase_descriptions.get(phase, f"Phase: {phase.value}"),
            ),
        )

    async def _complete_run(
        self,
        run: AnalysisRun,
        installation_id: int,
        owner: str,
        repo_name: str,
    ) -> None:
        """Complete the run and finalize check run.

        Note: The pipeline already updated the check run and stored trust scores.
        This method just marks the run as completed in the database.
        """
        session_factory = get_session_factory()

        with session_factory() as session:
            db_run = session.get(AnalysisRun, run.id)
            if not db_run:
                return

            db_run.status = AnalysisStatus.COMPLETED
            db_run.finished_at = datetime.now(UTC)
            if db_run.started_at:
                db_run.duration_ms = int((db_run.finished_at - db_run.started_at).total_seconds() * 1000)
            # Conclusion already set by pipeline based on gate
            db_run.locked_by = None
            db_run.locked_at = None
            db_run.heartbeat_at = None
            db_run.updated_at = datetime.now(UTC)
            session.commit()

        logger.info("run_completed", run_id=str(run.id), trust_score=run.trust_score)

    async def _release_current_run(
        self,
        status: AnalysisStatus,
        *,
        error_code: str | None = None,
        error_detail: str | None = None,
        status_reason: str | None = None,
    ) -> None:
        """Release the current run back to queue or mark as failed."""
        if not self._current_run:
            return

        run = self._current_run
        session_factory = get_session_factory()

        with session_factory() as session:
            db_run = session.get(AnalysisRun, run.id)
            if db_run:
                self._consumer.release_run(
                    session,
                    db_run,
                    status,
                    error_code=error_code,
                    error_detail=error_detail,
                    status_reason=status_reason,
                )
                session.commit()

        # Also update GitHub check run if it exists
        if run.check_run_id and run.repository_id and run.pull_request_id:
            try:
                with session_factory() as session:
                    repo = session.get(Repository, run.repository_id)
                    if repo:
                        installation_id = self._get_installation_id(session, repo)
                        if installation_id:
                            owner, repo_name = repo.full_name.split("/", 1)
                            if status == AnalysisStatus.FAILED:
                                await self._github_client.set_failed(
                                    installation_id=installation_id,
                                    owner=owner,
                                    repo=repo_name,
                                    check_run_id=run.check_run_id,
                                    error_message=error_detail or "Analysis failed",
                                )
                            elif status == AnalysisStatus.TIMED_OUT:
                                await self._github_client.set_timed_out(
                                    installation_id=installation_id,
                                    owner=owner,
                                    repo=repo_name,
                                    check_run_id=run.check_run_id,
                                )
            except Exception as e:
                logger.error("failed_to_update_check_run_on_release", error=str(e))

    def _get_installation_id(self, session: Session, repo: Repository) -> int | None:
        """Get GitHub installation ID for a repository."""
        installation = session.get(GitHubInstallation, repo.installation_id)
        return installation.github_installation_id if installation else None

    async def _heartbeat_loop(self, run_id: UUID) -> None:
        """Background heartbeat loop to extend lease while processing."""
        session_factory = get_session_factory()
        settings = get_settings()
        heartbeat_interval = min(settings.run_deadline_min * 60 // 3, 60)  # Every 1/3 of deadline, max 60s

        while self._running and self._current_run and self._current_run.id == run_id:
            try:
                await asyncio.sleep(heartbeat_interval)

                with session_factory() as session:
                    run = session.get(AnalysisRun, run_id)
                    if run and run.locked_by == self.worker_id:
                        still_owned = self._consumer.update_heartbeat(session, run)
                        if not still_owned:
                            logger.warning("lease_lost", run_id=str(run_id), worker_id=self.worker_id)
                            # Lease was stolen, cancel current processing
                            self._shutdown_event.set()
                            return
                        session.commit()
                    else:
                        # Run no longer exists or not ours
                        return

            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error("heartbeat_error", run_id=str(run_id), error=str(e))

    async def _reaper_loop(self) -> None:
        """Background reaper loop to recover stuck jobs."""
        session_factory = get_session_factory()

        while self._running:
            try:
                await asyncio.sleep(self.reaper_interval_s)

                with session_factory() as session:
                    actions = self._reaper.scan_and_recover(session)
                    for action in actions:
                        logger.info("reaper_action", **action)

            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error("reaper_error", error=str(e))


def run() -> None:
    """Run the worker process (entry point)."""
    uvloop.install()

    worker = Worker()

    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)

    def signal_handler(sig: int, frame: Any) -> None:
        logger.info("signal_received", signal=sig)
        loop.create_task(worker.stop())  # noqa: RUF006 - fire and forget for signal handler

    loop.add_signal_handler(signal.SIGINT, signal_handler, signal.SIGINT, None)
    loop.add_signal_handler(signal.SIGTERM, signal_handler, signal.SIGTERM, None)

    try:
        loop.run_until_complete(worker.start())
    except KeyboardInterrupt:
        pass
    finally:
        loop.run_until_complete(worker.stop())
        loop.close()


if __name__ == "__main__":
    run()
