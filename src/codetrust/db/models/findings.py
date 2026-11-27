"""SQLAlchemy models for findings, dispositions, and evidence artifacts."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Any
from uuid import UUID

if TYPE_CHECKING:
    from codetrust.db.models.github import PullRequest, Repository
    from codetrust.db.models.orgs import Organization
    from codetrust.db.models.runs import AnalysisRun, LLMCall

from sqlalchemy import (
    ARRAY,
    BigInteger,
    CheckConstraint,
    ForeignKey,
    Index,
    Numeric,
    SmallInteger,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from codetrust.db.models.base import (
    ArtifactType,
    Base,
    ConfidenceTier,
    DetectionMode,
    ExecutionOutcome,
    FindingCategory,
    FindingSource,
    FindingStatus,
    LLMVerdict,
    Severity,
    TimestampMixin,
    UUIDMixin,
)


class Finding(Base, UUIDMixin, TimestampMixin):
    __tablename__ = "findings"

    org_id: Mapped[UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
    )
    repository_id: Mapped[UUID] = mapped_column(
        ForeignKey("repositories.id", ondelete="CASCADE"),
        nullable=False,
    )
    pull_request_id: Mapped[UUID] = mapped_column(
        ForeignKey("pull_requests.id", ondelete="CASCADE"),
        nullable=False,
    )
    analysis_run_id: Mapped[UUID] = mapped_column(
        ForeignKey("analysis_runs.id", ondelete="CASCADE"),
        nullable=False,
    )
    fingerprint: Mapped[str] = mapped_column(Text, nullable=False)  # char(64)
    source: Mapped[FindingSource] = mapped_column(nullable=False)
    detection_mode: Mapped[DetectionMode] = mapped_column(nullable=False)
    rule_id: Mapped[str] = mapped_column(Text, nullable=False)
    cwe_ids: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False, default=list)
    category: Mapped[FindingCategory] = mapped_column(nullable=False)
    severity: Mapped[Severity] = mapped_column(nullable=False)
    initial_confidence_tier: Mapped[ConfidenceTier] = mapped_column(nullable=False)
    confidence_tier: Mapped[ConfidenceTier] = mapped_column(nullable=False)
    status: Mapped[FindingStatus] = mapped_column(nullable=False, default=FindingStatus.OPEN)
    is_in_diff: Mapped[bool] = mapped_column(nullable=False, default=True)
    file_path: Mapped[str] = mapped_column(Text, nullable=False)
    line_start: Mapped[int] = mapped_column(nullable=False)
    line_end: Mapped[int] = mapped_column(nullable=False)
    function_qualname: Mapped[str | None] = mapped_column(Text, nullable=True)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    snippet: Mapped[str | None] = mapped_column(Text, nullable=True)
    remediation_explanation: Mapped[str | None] = mapped_column(Text, nullable=True)
    remediation_patch: Mapped[str | None] = mapped_column(Text, nullable=True)
    llm_verdict: Mapped[LLMVerdict | None] = mapped_column(nullable=True)
    llm_confidence: Mapped[float | None] = mapped_column(Numeric(3, 2), nullable=True)
    llm_rationale: Mapped[str | None] = mapped_column(Text, nullable=True)
    score_impact: Mapped[float] = mapped_column(Numeric(6, 3), nullable=False, default=0)
    primary_evidence_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("evidence_artifacts.id", ondelete="SET NULL"),
        nullable=True,
    )
    status_changed_by: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    status_changed_at: Mapped[datetime | None] = mapped_column(nullable=True)
    status_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    github_review_comment_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    reported_at: Mapped[datetime | None] = mapped_column(nullable=True)
    raw: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)

    # Relationships
    org: Mapped[Organization] = relationship(backref="findings")
    repository: Mapped[Repository] = relationship(backref="findings")
    pull_request: Mapped[PullRequest] = relationship(backref="findings")
    run: Mapped[AnalysisRun] = relationship(back_populates="findings")
    primary_evidence: Mapped[EvidenceArtifact | None] = relationship(foreign_keys=[primary_evidence_id])
    evidence_artifacts: Mapped[list[EvidenceArtifact]] = relationship(
        back_populates="finding",
        foreign_keys="EvidenceArtifact.finding_id",
        cascade="all, delete-orphan",
    )

    __table_args__ = (
        UniqueConstraint("analysis_run_id", "fingerprint", name="uq_finding_run_fp"),
        Index("ix_findings_run_tier", "analysis_run_id", "confidence_tier", "severity"),
        Index("ix_findings_repo_fp", "repository_id", "fingerprint"),
        Index("ix_findings_pr", "pull_request_id", "created_at"),
        Index(
            "ix_findings_open_verified",
            "repository_id",
            "created_at",
            postgresql_where="confidence_tier IN ('HIGH','VERIFIED') AND status = 'OPEN'",
        ),
        Index("ix_findings_cwe", "cwe_ids", postgresql_using="gin"),
        Index("ix_findings_raw", "raw", postgresql_using="gin", postgresql_ops={"raw": "jsonb_path_ops"}),
        CheckConstraint("line_end >= line_start", name="ck_finding_lines"),
        CheckConstraint(
            "confidence_tier >= initial_confidence_tier OR status = 'SUPPRESSED_LLM'",
            name="ck_finding_tier_order",
        ),
        CheckConstraint(
            "confidence_tier NOT IN ('HIGH','VERIFIED') OR primary_evidence_id IS NOT NULL "
            "OR source IN ('DEPENDENCY','DUPLICATION')",
            name="ck_finding_evidence_required",
        ),
        CheckConstraint(
            "is_in_diff OR confidence_tier = 'LOW'",
            name="ck_finding_out_of_diff_low",
        ),
        CheckConstraint("jsonb_typeof(raw) = 'object'", name="ck_finding_raw_obj"),
        CheckConstraint("length(title) <= 300", name="ck_finding_title"),
        CheckConstraint("snippet IS NULL OR length(snippet) <= 4096", name="ck_finding_snippet"),
        CheckConstraint(
            "remediation_patch IS NULL OR length(remediation_patch) <= 20000", name="ck_finding_patch"
        ),
        CheckConstraint(
            "llm_confidence IS NULL OR (llm_confidence BETWEEN 0 AND 1)", name="ck_finding_llm_conf"
        ),
        CheckConstraint("llm_rationale IS NULL OR length(llm_rationale) <= 600", name="ck_finding_llm_rat"),
        CheckConstraint("status_note IS NULL OR length(status_note) <= 1000", name="ck_finding_note"),
        CheckConstraint("score_impact >= 0", name="ck_finding_score_impact"),
        CheckConstraint("line_start >= 1", name="ck_finding_line_start"),
    )


class FindingDisposition(Base):
    __tablename__ = "finding_dispositions"

    repository_id: Mapped[UUID] = mapped_column(
        ForeignKey("repositories.id", ondelete="CASCADE"),
        primary_key=True,
    )
    fingerprint: Mapped[str] = mapped_column(Text, primary_key=True)  # char(64)
    status: Mapped[FindingStatus] = mapped_column(nullable=False)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    set_by: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    set_at: Mapped[datetime] = mapped_column(nullable=False, default=datetime.utcnow)
    expires_at: Mapped[datetime | None] = mapped_column(nullable=True)

    __table_args__ = (
        CheckConstraint("status IN ('FALSE_POSITIVE','ACCEPTED_RISK')", name="ck_disp_status"),
        CheckConstraint("note IS NULL OR length(note) <= 1000", name="ck_disp_note"),
    )


class EvidenceArtifact(Base, UUIDMixin, TimestampMixin):
    __tablename__ = "evidence_artifacts"

    org_id: Mapped[UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
    )
    analysis_run_id: Mapped[UUID] = mapped_column(
        ForeignKey("analysis_runs.id", ondelete="CASCADE"),
        nullable=False,
    )
    finding_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("findings.id", ondelete="CASCADE"),
        nullable=True,
    )
    llm_call_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("llm_calls.id", ondelete="SET NULL"),
        nullable=True,
    )
    artifact_type: Mapped[ArtifactType] = mapped_column(nullable=False)
    target_file: Mapped[str | None] = mapped_column(Text, nullable=True)
    target_function: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Generated test / probe
    test_code: Mapped[str | None] = mapped_column(Text, nullable=True)
    test_code_sha256: Mapped[str | None] = mapped_column(Text, nullable=True)  # char(64)
    exploit_payload: Mapped[str | None] = mapped_column(Text, nullable=True)
    security_property: Mapped[str | None] = mapped_column(Text, nullable=True)
    expected_failure: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Sandbox execution
    sandbox_op: Mapped[str | None] = mapped_column(Text, nullable=True)
    sandbox_image_digest: Mapped[str | None] = mapped_column(Text, nullable=True)
    exit_code: Mapped[int | None] = mapped_column(nullable=True)
    outcome: Mapped[ExecutionOutcome | None] = mapped_column(nullable=True)
    duration_ms: Mapped[int | None] = mapped_column(nullable=True)
    stdout: Mapped[str | None] = mapped_column(Text, nullable=True)
    stderr: Mapped[str | None] = mapped_column(Text, nullable=True)
    stack_trace: Mapped[str | None] = mapped_column(Text, nullable=True)
    failure_signature: Mapped[str | None] = mapped_column(Text, nullable=True)
    repro_runs: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    repro_failures: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    control_outcome: Mapped[ExecutionOutcome | None] = mapped_column(nullable=True)
    control_patch: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Tautology filter / mutation attribution
    kept: Mapped[bool | None] = mapped_column(nullable=True)
    discard_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    kill_stats: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    coverage_summary: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    junit_summary: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    purged_at: Mapped[datetime | None] = mapped_column(nullable=True)

    # Relationships
    org: Mapped[Organization] = relationship(backref="evidence_artifacts")
    run: Mapped[AnalysisRun] = relationship(back_populates="evidence")
    finding: Mapped[Finding | None] = relationship(
        back_populates="evidence_artifacts",
        foreign_keys=[finding_id],
    )
    llm_call: Mapped[LLMCall | None] = relationship(backref="evidence_artifacts")

    __table_args__ = (
        Index("ix_evidence_run_type", "analysis_run_id", "artifact_type"),
        Index("ix_evidence_finding", "finding_id", postgresql_where="finding_id IS NOT NULL"),
        Index("ix_evidence_retention", "created_at", postgresql_where="purged_at IS NULL"),
        Index(
            "ix_evidence_kill_stats",
            "kill_stats",
            postgresql_using="gin",
            postgresql_ops={"kill_stats": "jsonb_path_ops"},
        ),
        CheckConstraint(
            "artifact_type NOT IN ('GENERATED_TEST','EXPLOIT_PROBE') OR test_code IS NOT NULL OR purged_at IS NOT NULL",
            name="ck_art_code_required",
        ),
        CheckConstraint("kept IS NULL OR artifact_type = 'GENERATED_TEST'", name="ck_art_kept_scope"),
        CheckConstraint(
            "repro_failures IS NULL OR (repro_runs IS NOT NULL AND repro_failures <= repro_runs)",
            name="ck_art_repro",
        ),
        CheckConstraint(
            "jsonb_typeof(kill_stats) = 'object' AND jsonb_typeof(coverage_summary) = 'object' "
            "AND jsonb_typeof(junit_summary) = 'object'",
            name="ck_art_json_obj",
        ),
        CheckConstraint("test_code IS NULL OR length(test_code) <= 20000", name="ck_art_test_code"),
        CheckConstraint("exploit_payload IS NULL OR length(exploit_payload) <= 2000", name="ck_art_payload"),
        CheckConstraint("security_property IS NULL OR length(security_property) <= 500", name="ck_art_prop"),
        CheckConstraint(
            "expected_failure IS NULL OR expected_failure IN ('ASSERTION','EXPECTED_EXCEPTION')",
            name="ck_art_exp_fail",
        ),
        CheckConstraint("duration_ms IS NULL OR duration_ms >= 0", name="ck_art_duration"),
        CheckConstraint("stdout IS NULL OR octet_length(stdout) <= 70000", name="ck_art_stdout"),
        CheckConstraint("stderr IS NULL OR octet_length(stderr) <= 70000", name="ck_art_stderr"),
        CheckConstraint("stack_trace IS NULL OR octet_length(stack_trace) <= 70000", name="ck_art_stack"),
        CheckConstraint("control_patch IS NULL OR length(control_patch) <= 20000", name="ck_art_ctrl_patch"),
        CheckConstraint("repro_runs IS NULL OR (repro_runs BETWEEN 1 AND 10)", name="ck_art_repro_runs"),
    )
