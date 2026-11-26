"""SQLAlchemy models for mutation testing."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID

if TYPE_CHECKING:
    from codetrust.db.models.orgs import Organization
    from codetrust.db.models.runs import AnalysisRun

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    Index,
    Numeric,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from codetrust.db.models.base import (
    Base,
    MutantStatus,
    MutationRunStatus,
    TimestampMixin,
    UUIDMixin,
)


class MutationRun(Base, UUIDMixin, TimestampMixin):
    __tablename__ = "mutation_runs"

    org_id: Mapped[UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
    )
    analysis_run_id: Mapped[UUID] = mapped_column(
        ForeignKey("analysis_runs.id", ondelete="CASCADE"),
        nullable=False,
    )
    target_file: Mapped[str] = mapped_column(Text, nullable=False)
    target_function: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[MutationRunStatus] = mapped_column(nullable=False)
    skip_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    total_mutants: Mapped[int] = mapped_column(nullable=False, default=0)
    killed: Mapped[int] = mapped_column(nullable=False, default=0)
    survived: Mapped[int] = mapped_column(nullable=False, default=0)
    timeout: Mapped[int] = mapped_column(nullable=False, default=0)
    errored: Mapped[int] = mapped_column(nullable=False, default=0)  # INVALID mutants
    not_run: Mapped[int] = mapped_column(nullable=False, default=0)
    # Computed columns
    valid_mutants: Mapped[int] = mapped_column(nullable=False, default=0)
    mutation_score: Mapped[float | None] = mapped_column(Numeric(5, 2), nullable=True)
    wilson_low: Mapped[float | None] = mapped_column(Numeric(5, 2), nullable=True)
    wilson_high: Mapped[float | None] = mapped_column(Numeric(5, 2), nullable=True)
    tests_considered: Mapped[int] = mapped_column(nullable=False, default=0)
    duration_ms: Mapped[int | None] = mapped_column(nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(nullable=True)

    # Relationships
    org: Mapped[Organization] = relationship(backref="mutation_runs")
    run: Mapped[AnalysisRun] = relationship(back_populates="mutation_runs")
    mutants: Mapped[list[Mutant]] = relationship(back_populates="run", cascade="all, delete-orphan")

    __table_args__ = (
        UniqueConstraint("analysis_run_id", "target_file", "target_function", name="uq_mut_run_target"),
        Index("ix_mutation_runs_run", "analysis_run_id"),
        CheckConstraint(
            "killed + survived + timeout + errored + not_run = total_mutants", name="ck_mut_counts"
        ),
        CheckConstraint("status <> 'SKIPPED' OR skip_reason IS NOT NULL", name="ck_mut_skip"),
        CheckConstraint(
            "wilson_low IS NULL OR wilson_high IS NULL OR wilson_low <= wilson_high", name="ck_mut_wilson"
        ),
        CheckConstraint("total_mutants >= 0", name="ck_mut_total"),
        CheckConstraint("killed >= 0", name="ck_mut_killed"),
        CheckConstraint("survived >= 0", name="ck_mut_survived"),
        CheckConstraint("timeout >= 0", name="ck_mut_timeout"),
        CheckConstraint("errored >= 0", name="ck_mut_errored"),
        CheckConstraint("not_run >= 0", name="ck_mut_not_run"),
        CheckConstraint("wilson_low BETWEEN 0 AND 100", name="ck_mut_wilson_low"),
        CheckConstraint("wilson_high BETWEEN 0 AND 100", name="ck_mut_wilson_high"),
        CheckConstraint("tests_considered >= 0", name="ck_mut_tests"),
        CheckConstraint("duration_ms IS NULL OR duration_ms >= 0", name="ck_mut_duration"),
    )


class Mutant(Base, UUIDMixin):
    __tablename__ = "mutants"

    mutation_run_id: Mapped[UUID] = mapped_column(
        ForeignKey("mutation_runs.id", ondelete="CASCADE"),
        nullable=False,
    )
    file_path: Mapped[str] = mapped_column(Text, nullable=False)
    line: Mapped[int] = mapped_column(nullable=False)
    col: Mapped[int] = mapped_column(nullable=False, default=0)
    operator: Mapped[str] = mapped_column(Text, nullable=False)
    original_snippet: Mapped[str] = mapped_column(Text, nullable=False)
    mutated_snippet: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[MutantStatus] = mapped_column(nullable=False)
    killed_by_test: Mapped[str | None] = mapped_column(Text, nullable=True)
    duration_ms: Mapped[int | None] = mapped_column(nullable=True)
    is_equivalent_suspect: Mapped[bool] = mapped_column(nullable=False, default=False)

    # Relationships
    run: Mapped[MutationRun] = relationship(back_populates="mutants")

    __table_args__ = (
        Index("ix_mutants_run_status", "mutation_run_id", "status"),
        CheckConstraint("line >= 1", name="ck_mutant_line"),
        CheckConstraint("col >= 0", name="ck_mutant_col"),
        CheckConstraint("length(original_snippet) <= 500", name="ck_mutant_orig"),
        CheckConstraint("length(mutated_snippet) <= 500", name="ck_mutant_mut"),
        CheckConstraint("status <> 'KILLED' OR killed_by_test IS NOT NULL", name="ck_mutant_killed_by"),
        CheckConstraint("duration_ms IS NULL OR duration_ms >= 0", name="ck_mutant_duration"),
    )
