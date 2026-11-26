"""SQLAlchemy 2.0 declarative base and common mixins."""

from __future__ import annotations

import enum
from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import DateTime, func
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )


class UUIDMixin:
    id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        primary_key=True,
        default=uuid4,
    )


# Enum types mapped to PostgreSQL enums
class AccountType(str, enum.Enum):
    USER = "USER"
    ORGANIZATION = "ORGANIZATION"


class OrgRole(str, enum.Enum):
    OWNER = "OWNER"
    ADMIN = "ADMIN"
    MEMBER = "MEMBER"


class RepositorySelection(str, enum.Enum):
    ALL = "ALL"
    SELECTED = "SELECTED"


class GateMode(str, enum.Enum):
    POINT = "POINT"
    LOWER_BOUND = "LOWER_BOUND"


class PRState(str, enum.Enum):
    OPEN = "OPEN"
    CLOSED = "CLOSED"
    MERGED = "MERGED"


class TriggerType(str, enum.Enum):
    WEBHOOK_OPENED = "WEBHOOK_OPENED"
    WEBHOOK_SYNCHRONIZE = "WEBHOOK_SYNCHRONIZE"
    WEBHOOK_REOPENED = "WEBHOOK_REOPENED"
    WEBHOOK_READY = "WEBHOOK_READY"
    MANUAL_RERUN = "MANUAL_RERUN"
    CHECK_RERUN = "CHECK_RERUN"


class AnalysisStatus(str, enum.Enum):
    QUEUED = "QUEUED"
    CLONING = "CLONING"
    TRIAGING = "TRIAGING"
    STATIC_SCANNING = "STATIC_SCANNING"
    GENERATING_TESTS = "GENERATING_TESTS"
    MUTATION_TESTING = "MUTATION_TESTING"
    SANDBOX_EXECUTING = "SANDBOX_EXECUTING"
    SCORING = "SCORING"
    REPORTING = "REPORTING"
    COMPLETED = "COMPLETED"
    PARTIAL_COMPLETED = "PARTIAL_COMPLETED"
    FAILED = "FAILED"
    TIMED_OUT = "TIMED_OUT"
    CANCELLED = "CANCELLED"


class RiskTier(str, enum.Enum):
    SKIP = "SKIP"
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"


class DynamicMode(str, enum.Enum):
    NONE_LOW_RISK = "NONE_LOW_RISK"
    NONE_FORK_POLICY = "NONE_FORK_POLICY"
    NONE_UNSUPPORTED = "NONE_UNSUPPORTED"
    NONE_DISABLED = "NONE_DISABLED"
    TESTS_AND_MUTATION = "TESTS_AND_MUTATION"
    FULL_EVIDENCE = "FULL_EVIDENCE"


class DimensionState(str, enum.Enum):
    EVALUATED = "EVALUATED"
    NOT_APPLICABLE = "NOT_APPLICABLE"
    UNAVAILABLE = "UNAVAILABLE"


class CheckConclusion(str, enum.Enum):
    SUCCESS = "SUCCESS"
    FAILURE = "FAILURE"
    NEUTRAL = "NEUTRAL"


class ReportStatus(str, enum.Enum):
    PENDING = "PENDING"
    POSTED = "POSTED"
    FAILED = "FAILED"
    SKIPPED = "SKIPPED"


class Severity(str, enum.Enum):
    CRITICAL = "CRITICAL"
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"
    INFO = "INFO"


class ConfidenceTier(str, enum.Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    VERIFIED = "VERIFIED"


class FindingSource(str, enum.Enum):
    SEMGREP = "SEMGREP"
    BANDIT = "BANDIT"
    LLM = "LLM"
    SANDBOX = "SANDBOX"
    DEPENDENCY = "DEPENDENCY"
    DUPLICATION = "DUPLICATION"


class DetectionMode(str, enum.Enum):
    TAINT = "TAINT"
    PATTERN = "PATTERN"
    API_MISUSE = "API_MISUSE"
    EXECUTION = "EXECUTION"


class FindingCategory(str, enum.Enum):
    INJECTION = "INJECTION"
    AUTHN_AUTHZ = "AUTHN_AUTHZ"
    CRYPTO = "CRYPTO"
    FILE_IO = "FILE_IO"
    DESERIALIZATION = "DESERIALIZATION"
    SSRF = "SSRF"
    SECRETS = "SECRETS"
    DEPENDENCY = "DEPENDENCY"
    LICENSE = "LICENSE"
    LOGIC = "LOGIC"
    RESOURCE = "RESOURCE"
    CI_CONFIG = "CI_CONFIG"
    QUALITY = "QUALITY"
    DUPLICATION = "DUPLICATION"
    OTHER = "OTHER"


class FindingStatus(str, enum.Enum):
    OPEN = "OPEN"
    SUPPRESSED_LLM = "SUPPRESSED_LLM"
    FALSE_POSITIVE = "FALSE_POSITIVE"
    ACCEPTED_RISK = "ACCEPTED_RISK"
    RESOLVED = "RESOLVED"
    NOT_REPRODUCED = "NOT_REPRODUCED"


class LLMVerdict(str, enum.Enum):
    TRUE_POSITIVE = "TRUE_POSITIVE"
    FALSE_POSITIVE = "FALSE_POSITIVE"
    UNCERTAIN = "UNCERTAIN"


class ArtifactType(str, enum.Enum):
    GENERATED_TEST = "GENERATED_TEST"
    EXPLOIT_PROBE = "EXPLOIT_PROBE"
    SANDBOX_EXECUTION = "SANDBOX_EXECUTION"
    CONTROL_EXECUTION = "CONTROL_EXECUTION"
    COVERAGE_REPORT = "COVERAGE_REPORT"
    MUTATION_REPORT = "MUTATION_REPORT"
    STATIC_RAW_OUTPUT = "STATIC_RAW_OUTPUT"


class ExecutionOutcome(str, enum.Enum):
    PASSED = "PASSED"
    FAILED_ASSERTION = "FAILED_ASSERTION"
    FAILED_EXCEPTION = "FAILED_EXCEPTION"
    ERROR_COLLECTION = "ERROR_COLLECTION"
    ERROR_ENVIRONMENT = "ERROR_ENVIRONMENT"
    TIMEOUT = "TIMEOUT"
    OOM_KILLED = "OOM_KILLED"
    OUTPUT_TRUNCATED = "OUTPUT_TRUNCATED"
    SANDBOX_ERROR = "SANDBOX_ERROR"


class MutationRunStatus(str, enum.Enum):
    COMPLETED = "COMPLETED"
    TIMED_OUT = "TIMED_OUT"
    SKIPPED = "SKIPPED"
    FAILED = "FAILED"


class MutantStatus(str, enum.Enum):
    KILLED = "KILLED"
    SURVIVED = "SURVIVED"
    TIMEOUT = "TIMEOUT"
    INVALID = "INVALID"
    NOT_RUN = "NOT_RUN"


class WebhookStatus(str, enum.Enum):
    RECEIVED = "RECEIVED"
    ENQUEUED = "ENQUEUED"
    IGNORED = "IGNORED"
    FAILED = "FAILED"


class AuditActorType(str, enum.Enum):
    USER = "USER"
    SYSTEM = "SYSTEM"
    GITHUB = "GITHUB"
    WORKER = "WORKER"


class LLMPurpose(str, enum.Enum):
    TRIAGE = "TRIAGE"
    TEST_GEN = "TEST_GEN"
    PROBE_GEN = "PROBE_GEN"
    PATCH_GEN = "PATCH_GEN"


class LLMCAllStatus(str, enum.Enum):
    OK = "OK"
    SCHEMA_INVALID = "SCHEMA_INVALID"
    REFUSED = "REFUSED"
    ERROR = "ERROR"
    TIMEOUT = "TIMEOUT"
    BUDGET_EXCEEDED = "BUDGET_EXCEEDED"
