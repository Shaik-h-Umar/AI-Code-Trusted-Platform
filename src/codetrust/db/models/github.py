"""SQLAlchemy models for GitHub installations, repositories, and pull requests."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Any
from uuid import UUID

if TYPE_CHECKING:
    from codetrust.db.models.orgs import Organization
    from codetrust.db.models.runs import AnalysisRun

from sqlalchemy import ARRAY, BigInteger, CheckConstraint, ForeignKey, Index, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from codetrust.db.models.base import (
    AccountType,
    Base,
    GateMode,
    PRState,
    RepositorySelection,
    TimestampMixin,
    UUIDMixin,
)


class GitHubInstallation(Base, UUIDMixin, TimestampMixin):
    __tablename__ = "github_installations"

    org_id: Mapped[UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
    )
    github_installation_id: Mapped[int] = mapped_column(BigInteger, nullable=False, unique=True)
    target_type: Mapped[AccountType] = mapped_column(nullable=False)
    repository_selection: Mapped[RepositorySelection] = mapped_column(
        nullable=False, default=RepositorySelection.SELECTED
    )
    permissions: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    subscribed_events: Mapped[list[Any]] = mapped_column(JSONB, nullable=False, default=list)
    suspended_at: Mapped[datetime | None] = mapped_column(nullable=True)
    uninstalled_at: Mapped[datetime | None] = mapped_column(nullable=True)

    # Relationships
    org: Mapped[Organization] = relationship(back_populates="installations")
    repositories: Mapped[list[Repository]] = relationship(
        back_populates="installation", cascade="all, delete-orphan"
    )

    __table_args__ = (
        Index("ix_installations_org", "org_id"),
        CheckConstraint("jsonb_typeof(permissions) = 'object'", name="ck_inst_permissions_obj"),
        CheckConstraint("jsonb_typeof(subscribed_events) = 'array'", name="ck_inst_events_arr"),
    )


class Repository(Base, UUIDMixin, TimestampMixin):
    __tablename__ = "repositories"

    org_id: Mapped[UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
    )
    installation_id: Mapped[UUID] = mapped_column(
        ForeignKey("github_installations.id", ondelete="CASCADE"),
        nullable=False,
    )
    github_repo_id: Mapped[int] = mapped_column(BigInteger, nullable=False, unique=True)
    full_name: Mapped[str] = mapped_column(Text, nullable=False)
    default_branch: Mapped[str] = mapped_column(Text, nullable=False, default="main")
    is_private: Mapped[bool] = mapped_column(nullable=False, default=True)
    primary_language: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Enablement & policy
    is_enabled: Mapped[bool] = mapped_column(nullable=False, default=False)
    trust_threshold: Mapped[int] = mapped_column(nullable=False, default=80)
    gate_mode: Mapped[GateMode] = mapped_column(nullable=False, default=GateMode.POINT)
    enforce_threshold: Mapped[bool] = mapped_column(nullable=False, default=False)
    block_on_verified: Mapped[bool] = mapped_column(nullable=False, default=True)
    target_branch_patterns: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False, default=list)
    branch_threshold_overrides: Mapped[list[Any]] = mapped_column(JSONB, nullable=False, default=list)
    risk_path_overrides: Mapped[list[Any]] = mapped_column(JSONB, nullable=False, default=list)
    ignore_globs: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False, default=list)
    license_denylist: Mapped[list[str]] = mapped_column(
        ARRAY(Text), nullable=False, default=lambda: ["GPL-2.0", "GPL-3.0", "AGPL-3.0", "SSPL-1.0"]
    )
    analyze_drafts: Mapped[bool] = mapped_column(nullable=False, default=False)
    dynamic_verification_enabled: Mapped[bool] = mapped_column(nullable=False, default=True)
    execute_fork_prs: Mapped[bool] = mapped_column(nullable=False, default=False)
    llm_enabled: Mapped[bool] = mapped_column(nullable=False, default=True)
    show_medium_inline: Mapped[bool] = mapped_column(nullable=False, default=False)
    show_low_confidence: Mapped[bool] = mapped_column(nullable=False, default=False)
    max_runs_per_day: Mapped[int] = mapped_column(nullable=False, default=50)
    max_llm_cost_usd_per_run: Mapped[float] = mapped_column(nullable=False, default=0.75)
    removed_at: Mapped[datetime | None] = mapped_column(nullable=True)

    # Relationships
    org: Mapped[Organization] = relationship(back_populates="repositories")
    installation: Mapped[GitHubInstallation] = relationship(back_populates="repositories")
    pull_requests: Mapped[list[PullRequest]] = relationship(
        back_populates="repository", cascade="all, delete-orphan"
    )
    analysis_runs: Mapped[list[AnalysisRun]] = relationship(
        back_populates="repository", cascade="all, delete-orphan"
    )

    __table_args__ = (
        Index("ix_repos_org", "org_id", postgresql_where="removed_at IS NULL"),
        Index("ix_repos_installation", "installation_id"),
        Index("ux_repos_fullname_active", "full_name", unique=True, postgresql_where="removed_at IS NULL"),
        CheckConstraint("full_name ~ '^[A-Za-z0-9._-]+/[A-Za-z0-9._-]+$'", name="ck_repo_fullname_format"),
        CheckConstraint("trust_threshold BETWEEN 0 AND 100", name="ck_repo_trust_threshold"),
        CheckConstraint(
            "jsonb_typeof(branch_threshold_overrides) = 'array'", name="ck_repo_branch_overrides"
        ),
        CheckConstraint("jsonb_typeof(risk_path_overrides) = 'array'", name="ck_repo_risk_overrides"),
        CheckConstraint(
            "cardinality(target_branch_patterns) BETWEEN 1 AND 20", name="ck_repo_branch_patterns"
        ),
        CheckConstraint("max_runs_per_day BETWEEN 1 AND 1000", name="ck_repo_max_runs"),
        CheckConstraint("max_llm_cost_usd_per_run >= 0", name="ck_repo_max_llm_cost"),
    )


class PullRequest(Base, UUIDMixin, TimestampMixin):
    __tablename__ = "pull_requests"

    org_id: Mapped[UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
    )
    repository_id: Mapped[UUID] = mapped_column(
        ForeignKey("repositories.id", ondelete="CASCADE"),
        nullable=False,
    )
    github_pr_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    number: Mapped[int] = mapped_column(nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False, default="")
    author_login: Mapped[str] = mapped_column(Text, nullable=False)
    author_association: Mapped[str] = mapped_column(Text, nullable=False, default="NONE")
    state: Mapped[PRState] = mapped_column(nullable=False, default=PRState.OPEN)
    is_draft: Mapped[bool] = mapped_column(nullable=False, default=False)
    base_ref: Mapped[str] = mapped_column(Text, nullable=False)
    head_ref: Mapped[str] = mapped_column(Text, nullable=False)
    head_repo_full_name: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_fork: Mapped[bool] = mapped_column(nullable=False, default=False)
    latest_head_sha: Mapped[str] = mapped_column(Text, nullable=False)
    base_sha: Mapped[str | None] = mapped_column(Text, nullable=True)
    latest_run_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("analysis_runs.id", ondelete="SET NULL"), nullable=True
    )
    opened_at: Mapped[datetime | None] = mapped_column(nullable=True)
    closed_at: Mapped[datetime | None] = mapped_column(nullable=True)
    merged_at: Mapped[datetime | None] = mapped_column(nullable=True)

    # Relationships
    org: Mapped[Organization] = relationship(backref="pull_requests")
    repository: Mapped[Repository] = relationship(back_populates="pull_requests")
    analysis_runs: Mapped[list[AnalysisRun]] = relationship(
        back_populates="pull_request",
        foreign_keys="AnalysisRun.pull_request_id",
        cascade="all, delete-orphan",
    )
    latest_run: Mapped[AnalysisRun | None] = relationship(foreign_keys=[latest_run_id])

    __table_args__ = (
        UniqueConstraint("repository_id", "number", name="uq_pr_repo_number"),
        UniqueConstraint("github_pr_id", name="uq_pr_github_id"),
        Index("ix_pr_repo_state", "repository_id", "state", "updated_at"),
        Index("ix_pr_org", "org_id"),
        CheckConstraint("number > 0", name="ck_pr_number"),
        CheckConstraint(
            "author_association IN ('OWNER','MEMBER','COLLABORATOR','CONTRIBUTOR','FIRST_TIME_CONTRIBUTOR','FIRST_TIMER','MANNEQUIN','NONE')",
            name="ck_pr_author_association",
        ),
        CheckConstraint("latest_head_sha ~ '^[0-9a-f]{40}$'", name="ck_pr_head_sha"),
        CheckConstraint("state = 'OPEN' OR closed_at IS NOT NULL", name="ck_pr_closed"),
    )
