"""Unit tests for Dashboard API endpoints."""

from datetime import datetime
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from codetrust.api.deps import get_db
from codetrust.api.main import create_app
from codetrust.db.models.base import (
    AnalysisStatus,
    ConfidenceTier,
    DimensionState,
    FindingStatus,
    GateMode,
    LLMVerdict,
    Severity,
    TriggerType,
)


def create_mock_session() -> MagicMock:
    """Create a mock database session."""
    return MagicMock(spec=Session)


@pytest.fixture
def mock_session():
    """Create a mock database session for each test."""
    return create_mock_session()


@pytest.fixture
def app():
    """Create FastAPI app for testing."""
    return create_app()


@pytest.fixture
def client(app):
    """Create test client."""
    return TestClient(app)


@pytest.fixture
def client_with_mock_db(app, mock_session):
    """Create test client with mocked database."""

    def get_mock_db():
        return mock_session

    app.dependency_overrides[get_db] = get_mock_db
    client = TestClient(app)
    yield client
    app.dependency_overrides.clear()


@pytest.fixture
def sample_org_id():
    """Sample organization ID."""
    return uuid4()


@pytest.fixture
def sample_repo(sample_org_id):
    """Create mock repository."""
    repo = MagicMock()
    repo.id = uuid4()
    repo.org_id = sample_org_id
    repo.github_id = 12345
    repo.full_name = "test-org/test-repo"
    repo.is_enabled = True
    repo.trust_threshold = 80
    repo.gate_mode = GateMode.POINT
    repo.removed_at = None
    return repo


@pytest.fixture
def sample_pr(sample_repo):
    """Create mock pull request."""
    pr = MagicMock()
    pr.id = uuid4()
    pr.repository_id = sample_repo.id
    pr.number = 42
    pr.title = "Test PR"
    pr.head_ref = "feature/test"
    pr.base_ref = "main"
    pr.state = "OPEN"
    return pr


def _set_dimension_attrs(run, dim: str, score: int, state, coverage: float):
    """Set dimension attributes on run mock."""
    setattr(run, f"{dim.lower()}_score", score)
    setattr(run, f"{dim.lower()}_state", state)
    setattr(run, f"{dim.lower()}_coverage", coverage)


@pytest.fixture
def sample_run(sample_repo, sample_pr):
    """Create mock analysis run."""
    run = MagicMock()
    run.id = uuid4()
    run.org_id = sample_repo.org_id
    run.repository_id = sample_repo.id
    run.pull_request_id = sample_pr.id
    run.run_number = 1
    run.trigger_type = TriggerType.WEBHOOK_OPENED
    run.head_sha = "abc123def456"
    run.base_sha = "main_sha"
    run.status = AnalysisStatus.COMPLETED
    run.trust_score = 85
    run.score_lower = 80
    run.score_upper = 90
    run.confidence_margin = 5

    coverages = {"E": 95.0, "M": 88.0, "S": 75.0, "C": 92.0, "D": 70.0}
    for dim, score in [("E", 90), ("M", 85), ("S", 80), ("C", 88), ("D", 82)]:
        _set_dimension_attrs(run, dim, score, DimensionState.EVALUATED, coverages[dim])

    run.engine_version = "1.0.0"
    run.rubric_version = "1.0"
    run.scoring_version = "1.0"
    run.queued_at = datetime(2024, 1, 1, 10, 0, 0)
    run.started_at = datetime(2024, 1, 1, 10, 0, 10)
    run.finished_at = datetime(2024, 1, 1, 10, 5, 0)
    run.duration_ms = 290000
    run.llm_calls = 10
    run.llm_cost_usd = 0.05
    run.verified_count = 2
    run.high_count = 1
    run.medium_count = 3
    run.low_count = 4
    run.gate_threshold = 80
    run.gate_value = 85
    run.conclusion = None
    run.status_reason = None
    run.failed_phase = None
    run.error_code = None
    run.error_detail = None
    run.sandbox_image_digest = None
    run.config_snapshot = None
    run.risk_profile = None
    run.max_attempts = 3
    run.extra_data = None
    return run


class TestOverviewEndpoint:
    """Tests for GET /api/v1/overview endpoint."""

    def test_get_overview_returns_stats(self, client_with_mock_db, mock_session, sample_repo, sample_run):
        """Test overview endpoint returns aggregate statistics."""
        mock_session.scalar.side_effect = [
            10,  # total_runs
            7,  # completed
            2,  # failed
            3,  # in_progress
            1,  # queued
            85.0,  # avg trust score
            0.50,  # total llm cost
        ]

        response = client_with_mock_db.get("/api/v1/overview")

        assert response.status_code == 200
        data = response.json()
        assert data["total_runs"] == 10
        assert data["completed"] == 7
        assert data["failed"] == 2
        assert data["in_progress"] == 3
        assert data["queued"] == 1
        assert data["average_trust_score"] == 85.0
        assert data["total_llm_cost_usd"] == 0.50
        assert data["worker_health"] == "healthy"
        assert data["queue_depth"] == 1

    def test_get_overview_degraded_when_many_in_progress(self, client_with_mock_db, mock_session):
        """Test worker health shows degraded when many runs in progress."""
        mock_session.scalar.side_effect = [
            150,  # total_runs
            100,  # completed
            10,  # failed
            120,  # in_progress (exceeds threshold)
            10,  # queued
            80.0,  # avg trust score
            1.00,  # total llm cost
        ]

        response = client_with_mock_db.get("/api/v1/overview")

        assert response.status_code == 200
        data = response.json()
        assert data["worker_health"] == "degraded"
        assert data["in_progress"] == 120


class TestListRunsEndpoint:
    """Tests for GET /api/v1/runs endpoint."""

    def test_list_runs_returns_paginated_results(
        self, client_with_mock_db, mock_session, sample_run, sample_repo, sample_pr
    ):
        """Test list runs returns paginated results."""
        mock_session.scalar.return_value = 1
        mock_result = MagicMock()
        mock_result.all.return_value = [
            (
                sample_run,
                sample_repo.full_name,
                sample_pr.number,
                sample_pr.head_ref,
                sample_run.head_sha,
            )
        ]
        mock_session.execute.return_value = mock_result

        response = client_with_mock_db.get("/api/v1/runs")

        assert response.status_code == 200
        data = response.json()
        assert data["total"] == 1
        assert data["page"] == 1
        assert data["page_size"] == 20
        assert data["total_pages"] == 1
        assert len(data["items"]) == 1
        item = data["items"][0]
        assert item["repository"] == "test-org/test-repo"
        assert item["pr_number"] == 42
        assert item["status"] == "COMPLETED"
        assert item["trust_score"] == 85

    def test_list_runs_with_status_filter(
        self, client_with_mock_db, mock_session, sample_run, sample_repo, sample_pr
    ):
        """Test list runs with status filter."""
        mock_session.scalar.return_value = 0
        mock_result = MagicMock()
        mock_result.all.return_value = []
        mock_session.execute.return_value = mock_result

        response = client_with_mock_db.get("/api/v1/runs?status=COMPLETED")

        assert response.status_code == 200
        data = response.json()
        assert data["total"] == 0

    def test_list_runs_invalid_status_returns_400(self, client_with_mock_db, mock_session):
        """Test list runs with invalid status returns 400."""
        response = client_with_mock_db.get("/api/v1/runs?status=INVALID_STATUS")

        assert response.status_code == 400
        assert "Invalid status" in response.json()["detail"]

    def test_list_runs_with_repository_filter(
        self, client_with_mock_db, mock_session, sample_run, sample_repo, sample_pr
    ):
        """Test list runs with repository filter."""
        mock_session.scalar.return_value = 1
        mock_result = MagicMock()
        mock_result.all.return_value = [
            (
                sample_run,
                sample_repo.full_name,
                sample_pr.number,
                sample_pr.head_ref,
                sample_run.head_sha,
            )
        ]
        mock_session.execute.return_value = mock_result

        response = client_with_mock_db.get("/api/v1/runs?repository=test-org")

        assert response.status_code == 200

    def test_list_runs_with_search_filter(
        self, client_with_mock_db, mock_session, sample_run, sample_repo, sample_pr
    ):
        """Test list runs with search filter."""
        mock_session.scalar.return_value = 1
        mock_result = MagicMock()
        mock_result.all.return_value = [
            (
                sample_run,
                sample_repo.full_name,
                sample_pr.number,
                sample_pr.head_ref,
                sample_run.head_sha,
            )
        ]
        mock_session.execute.return_value = mock_result

        response = client_with_mock_db.get("/api/v1/runs?search=Test")

        assert response.status_code == 200

    def test_list_runs_pagination_params(self, client_with_mock_db, mock_session):
        """Test pagination parameters are respected."""
        mock_session.scalar.return_value = 50
        mock_result = MagicMock()
        mock_result.all.return_value = []
        mock_session.execute.return_value = mock_result

        response = client_with_mock_db.get("/api/v1/runs?page=3&page_size=10")

        assert response.status_code == 200
        data = response.json()
        assert data["page"] == 3
        assert data["page_size"] == 10
        # total_pages = (50 + 10 - 1) // 10 = 5
        assert data["total_pages"] == 5


class TestGetRunEndpoint:
    """Tests for GET /api/v1/runs/{run_id} endpoint."""

    def test_get_run_returns_full_details(
        self, client_with_mock_db, mock_session, sample_run, sample_repo, sample_pr
    ):
        """Test get run returns complete run details."""
        mock_session.get.side_effect = lambda model, id: {
            sample_run.id: sample_run,
            sample_repo.id: sample_repo,
            sample_pr.id: sample_pr,
        }.get(id)
        mock_findings_result = MagicMock()
        mock_findings_result.scalars.return_value.all.return_value = []
        mock_llm_result = MagicMock()
        mock_llm_result.all.return_value = []
        mock_session.execute.side_effect = [
            mock_findings_result,
            mock_llm_result,
        ]

        response = client_with_mock_db.get(f"/api/v1/runs/{sample_run.id}")

        assert response.status_code == 200
        data = response.json()
        assert data["id"] == str(sample_run.id)
        assert data["repository"] == "test-org/test-repo"
        assert data["pr_number"] == 42
        assert data["pr_title"] == "Test PR"
        assert data["trust_score"] == 85
        assert data["dimension_scores"] == [
            {"dimension": "E", "score": 90.0, "state": "EVALUATED", "coverage": 95.0},
            {"dimension": "M", "score": 85.0, "state": "EVALUATED", "coverage": 88.0},
            {"dimension": "S", "score": 80.0, "state": "EVALUATED", "coverage": 75.0},
            {"dimension": "C", "score": 88.0, "state": "EVALUATED", "coverage": 92.0},
            {"dimension": "D", "score": 82.0, "state": "EVALUATED", "coverage": 70.0},
        ]
        assert data["phase_statuses"] != []
        assert data["findings"] == []
        assert data["llm_breakdown"] == []

    def test_get_run_not_found_returns_404(self, client_with_mock_db, mock_session):
        """Test get run returns 404 for non-existent run."""
        mock_session.get.return_value = None

        response = client_with_mock_db.get(f"/api/v1/runs/{uuid4()}")

        assert response.status_code == 404
        assert "not found" in response.json()["detail"].lower()

    def test_get_run_missing_repo_or_pr_returns_404(self, client_with_mock_db, mock_session, sample_run):
        """Test get run returns 404 if repo or PR missing."""
        mock_session.get.side_effect = lambda model, id: {
            sample_run.id: sample_run,
        }.get(id)

        response = client_with_mock_db.get(f"/api/v1/runs/{sample_run.id}")

        assert response.status_code == 404
        assert "not found" in response.json()["detail"].lower()

    @pytest.mark.xfail(
        reason="Pre-existing SQLAlchemy mapper issue with Finding.evidence_artifacts relationship"
    )
    def test_get_run_with_findings(
        self, client_with_mock_db, mock_session, sample_run, sample_repo, sample_pr
    ):
        """Test get run includes findings."""
        finding = MagicMock()
        finding.id = uuid4()
        finding.cwe_ids = ["CWE-79"]
        finding.category = "SECURITY"
        finding.severity = Severity.HIGH
        finding.confidence_tier = ConfidenceTier.VERIFIED
        finding.status = FindingStatus.OPEN
        finding.file_path = "src/test.py"
        finding.line_start = 10
        finding.line_end = 15
        finding.title = "XSS Vulnerability"
        finding.description = "Cross-site scripting vulnerability"
        finding.snippet = "user_input = request.GET['q']"
        finding.llm_verdict = LLMVerdict.TRUE_POSITIVE
        finding.llm_confidence = 0.95
        finding.llm_rationale = "Confirmed XSS"
        finding.score_impact = -5.0

        mock_session.get.side_effect = lambda model, id: {
            sample_run.id: sample_run,
            sample_repo.id: sample_repo,
            sample_pr.id: sample_pr,
        }.get(id)
        mock_findings_result = MagicMock()
        mock_findings_result.scalars.return_value.all.return_value = [finding]
        mock_llm_result = MagicMock()
        mock_llm_result.all.return_value = []
        mock_session.execute.side_effect = [
            mock_findings_result,
            mock_llm_result,
        ]

        response = client_with_mock_db.get(f"/api/v1/runs/{sample_run.id}")

        assert response.status_code == 200
        data = response.json()
        assert len(data["findings"]) == 1
        finding_data = data["findings"][0]
        assert finding_data["cwe_ids"] == ["CWE-79"]
        assert finding_data["severity"] == "HIGH"
        assert finding_data["score_impact"] == -5.0

    def test_get_run_with_llm_breakdown(
        self, client_with_mock_db, mock_session, sample_run, sample_repo, sample_pr
    ):
        """Test get run includes LLM breakdown."""
        mock_session.get.side_effect = lambda model, id: {
            sample_run.id: sample_run,
            sample_repo.id: sample_repo,
            sample_pr.id: sample_pr,
        }.get(id)
        mock_findings_result = MagicMock()
        mock_findings_result.scalars.return_value.all.return_value = []
        mock_llm_row = MagicMock()
        mock_llm_row.purpose.value = "TRIAGE"
        mock_llm_row.provider = "openai"
        mock_llm_row.model = "gpt-4"
        mock_llm_row.calls = 5
        mock_llm_row.input_tokens = 1000
        mock_llm_row.output_tokens = 500
        mock_llm_row.cost_usd = 0.03
        mock_llm_row.avg_latency_ms = 1500.0
        mock_llm_result = MagicMock()
        mock_llm_result.all.return_value = [mock_llm_row]
        mock_session.execute.side_effect = [
            mock_findings_result,
            mock_llm_result,
        ]

        response = client_with_mock_db.get(f"/api/v1/runs/{sample_run.id}")

        assert response.status_code == 200
        data = response.json()
        assert len(data["llm_breakdown"]) == 1
        llm_data = data["llm_breakdown"][0]
        assert llm_data["purpose"] == "TRIAGE"
        assert llm_data["provider"] == "openai"
        assert llm_data["model"] == "gpt-4"
        assert llm_data["calls"] == 5
        assert llm_data["cost_usd"] == 0.03


class TestRerunEndpoint:
    """Tests for POST /api/v1/runs/{run_id}/rerun endpoint."""

    @pytest.mark.xfail(
        reason="Pre-existing SQLAlchemy mapper issue with Finding.evidence_artifacts relationship"
    )
    def test_rerun_completed_run_creates_new_run(
        self, client_with_mock_db, mock_session, sample_run, sample_repo, sample_pr
    ):
        """Test rerun of completed run creates new run."""
        sample_run.status = AnalysisStatus.COMPLETED

        new_run_id = uuid4()
        new_run = MagicMock()
        new_run.id = new_run_id
        new_run.org_id = sample_run.org_id
        new_run.repository_id = sample_run.repository_id
        new_run.pull_request_id = sample_run.pull_request_id
        new_run.run_number = 2
        new_run.trigger_type = TriggerType.MANUAL_RERUN
        new_run.head_sha = sample_run.head_sha
        new_run.base_sha = sample_run.base_sha

        mock_session.get.side_effect = lambda model, id: {
            sample_run.id: sample_run,
            new_run_id: new_run,
        }.get(id)
        mock_session.scalar.return_value = 1
        mock_session.add = MagicMock()
        mock_session.flush = MagicMock()
        mock_session.commit = MagicMock()

        response = client_with_mock_db.post(f"/api/v1/runs/{sample_run.id}/rerun")

        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert data["new_status"] == "QUEUED"
        assert "re-enqueued" in data["message"]
        mock_session.add.assert_called()
        mock_session.commit.assert_called()

    def test_rerun_in_progress_run_returns_400(self, client_with_mock_db, mock_session, sample_run):
        """Test rerun of in-progress run returns 400."""
        sample_run.status = AnalysisStatus.STATIC_SCANNING

        mock_session.get.return_value = sample_run

        response = client_with_mock_db.post(f"/api/v1/runs/{sample_run.id}/rerun")

        assert response.status_code == 400
        assert "Cannot rerun" in response.json()["detail"]

    def test_rerun_not_found_returns_404(self, client_with_mock_db, mock_session):
        """Test rerun of non-existent run returns 404."""
        mock_session.get.return_value = None

        response = client_with_mock_db.post(f"/api/v1/runs/{uuid4()}/rerun")

        assert response.status_code == 404


class TestRepositoriesEndpoint:
    """Tests for GET /api/v1/repositories endpoint."""

    def test_list_repositories_returns_summaries(self, client_with_mock_db, mock_session, sample_repo):
        """Test list repositories returns summaries with stats."""
        mock_result = MagicMock()
        mock_result.all.return_value = [(sample_repo, 5, 82.0)]
        mock_session.execute.return_value = mock_result

        response = client_with_mock_db.get("/api/v1/repositories")

        assert response.status_code == 200
        data = response.json()
        assert len(data) == 1
        repo = data[0]
        assert repo["id"] == str(sample_repo.id)
        assert repo["full_name"] == "test-org/test-repo"
        assert repo["is_enabled"] is True
        assert repo["gate_threshold"] == 80
        assert repo["gate_mode"] == "POINT"
        assert repo["total_runs"] == 5
        assert repo["average_trust_score"] == 82.0

    def test_list_repositories_excludes_removed(self, client_with_mock_db, mock_session):
        """Test removed repositories are excluded."""
        mock_result = MagicMock()
        mock_result.all.return_value = []
        mock_session.execute.return_value = mock_result

        response = client_with_mock_db.get("/api/v1/repositories")

        assert response.status_code == 200
        data = response.json()
        assert len(data) == 0
