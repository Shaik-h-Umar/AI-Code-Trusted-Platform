# AI Code Trust Platform Created By UMAR

> **Risk-targeted, evidence-based code trust for pull requests**

An automated code review platform that combines static analysis, mutation testing, sandbox execution, and LLM-assisted verification to compute a **Trust Score** for every pull request. Built for teams that need rigorous, auditable quality gates without slowing down development.

---

## 🎯 What It Does

| Dimension | What It Measures | Weight |
|-----------|------------------|--------|
| **E** - Evidence | Test coverage, mutation score, sandbox execution results | 25% |
| **M** - Maintainability | Cyclomatic complexity, cognitive complexity, code smells | 20% |
| **S** - Security | Verified vulnerabilities (CWE-mapped), exploitability | 25% |
| **C** - Correctness | Type safety, contract adherence, API compatibility | 15% |
| **D** - Dependencies | Supply chain risk, license compliance, known CVEs | 15% |

**Trust Score = Weighted aggregate (0–100)** with confidence intervals from bootstrap resampling.

---

## 🏗 Architecture

```
┌─────────────┐     ┌─────────────┐     ┌─────────────┐
│   GitHub    │────▶│  API Layer  │────▶│  PostgreSQL │
│  Webhooks   │     │  (FastAPI)  │     │  + RLS      │
└─────────────┘     └──────┬──────┘     └─────────────┘
                           │
              ┌────────────┼────────────┐
              ▼            ▼            ▼
         ┌─────────┐ ┌───────────┐ ┌───────────┐
         │ Worker  │ │  Jobs     │ │  Sandbox  │
         │ Pool    │ │ (Retention│ │ (Rootless │
         │         │ │  Reaper,  │ │  Podman,  │
         │         │ │  Sandbox) │ │  No Net)  │
         └─────────┘ └───────────┘ └───────────┘
```

### Analysis Pipeline (8 Phases)

1. **CLONING** — Shallow clone PR repo at base/head SHAs
2. **TRIAGING** — LLM-assisted file classification & test mapping
3. **STATIC_SCANNING** — Bandit, Semgrep, ESLint, TypeScript, dependency audit
4. **GENERATING_TESTS** — LLM generates targeted unit/integration tests
5. **MUTATION_TESTING** — Mutmut kills mutants in sandbox
6. **SANDBOX_EXECUTING** — Runs generated + existing tests in isolated container
7. **SCORING** — Computes Trust Score with confidence intervals
8. **REPORTING** — Posts GitHub Check Run with findings, SARIF, and gate verdict

---

## 🚀 Quick Start

### Prerequisites
- **Docker/Podman** with rootless support
- **Python 3.12+** (for local development)
- **Node 22+** (for frontend)
- **PostgreSQL 16+** (via Docker Compose)

### Local Development

```bash
# 1. Start infrastructure
docker compose up -d postgres

# 2. Install Python deps (using uv)
uv sync --all-packages --frozen

# 3. Run migrations
uv run alembic upgrade head

# 4. Start API server
uv run codetrust-api
# → http://localhost:8000

# 5. Start worker (in another terminal)
uv run codetrust-worker

# 6. Start frontend (in another terminal)
cd frontend && npm install && npm run dev
# → http://localhost:5173
```

### Demo Mode (No Backend Required)

The frontend includes a **demo data fallback** that works without any backend:

```bash
cd frontend && npm install && npm run dev
```

Visit `http://localhost:5173` — you'll see:
- Overview dashboard with KPIs and trust score trends
- Filterable runs table with 20 sample analysis runs
- Run detail view with phase stepper, findings, LLM breakdown
- Repositories page with gate configuration

---

## 🐳 Production Deployment

### Docker Images (Multi-stage, Optimized)

```bash
# Build all images
docker build -t codetrust-api:latest .
docker build -t codetrust-sandbox:latest -f sandbox/Dockerfile .
docker build -t codetrust-frontend:latest -f frontend/Dockerfile frontend

# Or use docker-compose
docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d
```

### Environment Configuration

All secrets via **Docker secrets** or environment variables:

```yaml
# docker-compose.prod.yml
secrets:
  llm_api_key:
    external: true
  github_app_private_key:
    external: true
  # ... etc
```

Required settings (see `src/codetrust/config.py`):

| Variable | Description | Required |
|----------|-------------|----------|
| `DATABASE_URL` | PostgreSQL connection string | Yes |
| `LLM_API_KEY` | NVIDIA NIM / OpenAI-compatible API key | For LLM features |
| `LLM_BASE_URL` | Override default NVIDIA NIM endpoint | No |
| `GITHUB_APP_ID` | GitHub App ID for Check Runs | For webhook auth |
| `GITHUB_WEBHOOK_SECRET` | Validate incoming webhooks | Yes |

---

## 📊 Dashboard (React 19 + TypeScript + Tailwind v4)

```
frontend/
├── src/
│   ├── api/           # Typed API client + demo data fallback
│   ├── components/    # Reusable UI (Button, Card, Table, etc.)
│   ├── hooks/         # React Query-style data fetching
│   ├── layout/        # Sidebar, TopBar, responsive layout
│   ├── pages/         # Overview, Runs, RunDetail, Repositories
│   └── types/         # TypeScript interfaces (synced with Pydantic)
├── Dockerfile         # Multi-stage: Node build → Nginx
├── nginx.conf         # Proxies /api to backend service
└── vite.config.ts     # Vite + @tailwindcss/vite + API proxy
```

### Key Features
- **Auto-fallback to demo data** when backend unreachable
- **Real-time API health indicator** in top bar
- **Phase stepper** with live status (pending/active/completed/failed)
- **Trust Score Card** with dimension breakdown + confidence intervals
- **Findings panel** with severity/verdict filtering
- **Responsive design** (mobile sidebar drawer, desktop fixed)

---

## 🔒 Security

- **Rootless Podman sandbox** — `--network=none`, read-only mounts (`:ro,Z`)
- **Tinyproxy egress allowlist** — Only approved domains for LLM calls
- **Seccomp-bpf profile** — Blocks `ptrace`, `process_vm_writev`, etc.
- **RLS (Row-Level Security)** — Tenant isolation via PostgreSQL policies
- **Structured JSON logging** — `run_id` correlation across services
- **Gitleaks + Trivy** in CI — Secret & vulnerability scanning

---

## 📈 Observability

- **Prometheus `/metrics`** — Custom registry with:
  - `codetrust_runs_total{status,phase}`
  - `codetrust_trust_score{dimension}`
  - `codetrust_llm_cost_usd_total{provider,model}`
  - `codetrust_sandbox_duration_seconds`
  - `codetrust_db_pool_*`
- **Structured logging** (structlog) — `run_id`, `phase`, `worker_id` on every line
- **Health endpoint** — `/health` with DB, worker, queue checks

---

## 🧪 Testing & Quality Gates

```bash
# Unit + integration (excludes sandbox/e2e)
uv run pytest -m "not sandbox and not e2e" --cov=codetrust --cov-fail-under=80

# Linting & formatting
uv run ruff check . && uv run ruff format --check .

# Type checking (strict)
uv run mypy

# Import contracts
uv run lint-imports

# Frontend
cd frontend && npx tsc --noEmit && npm run lint && npm run build
```

**Current coverage: ~86%** (target: ≥80%)

---

## 📁 Project Structure

```
AI_TRUSTED_CODE_PLATFORM/
├── .github/workflows/ci.yml      # GitHub Actions CI pipeline
├── db/
│   ├── schema.sql                # PostgreSQL schema + RLS + audit triggers
│   └── migrations/               # Alembic migrations
├── sandbox/
│   ├── Dockerfile                # Rootless Podman sandbox image
│   ├── requirements.lock         # Pinned deps with hashes
│   ├── rules/                    # YAML detection rules (CWE-mapped)
│   └── seccomp.json              # Seccomp-bpf profile
├── src/codetrust/
│   ├── api/                      # FastAPI app + routes
│   │   ├── routes/dashboard.py   # 5 REST endpoints for UI
│   │   └── main.py               # CORS, lifespan, health
│   ├── config.py                 # Pydantic Settings + Docker secrets
│   ├── db/                       # SQLAlchemy 2.0 + session management
│   ├── jobs/                     # Retention, Reaper, Sandbox CLI
│   ├── llm/                      # OpenAI-compatible client + protocol
│   ├── observability/            # Metrics, logging, tracing
│   ├── scoring/                  # Trust Score calculator
│   ├── static_analysis/          # Bandit, Semgrep, normalizer
│   ├── triage/                   # LLM file classification
│   ├── mutation/                 # Mutmut orchestration
│   ├── sandbox/                  # Podman runner + Tinyproxy
│   └── worker/                   # Pipeline consumer
├── packages/ct-agent/            # Sandbox agent (installed in sandbox)
├── frontend/                     # React 19 dashboard (see above)
├── tests/
│   ├── unit/                     # Fast, mocked tests
│   ├── integration/              # DB-backed tests
│   └── e2e/                      # Full pipeline with fake GitHub
├── pyproject.toml                # uv workspace, deps, tool config
├── docker-compose.yml            # Local dev stack
├── Dockerfile                    # API image (multi-stage)
└── README.md                     # This file
```

---

## 🔄 CI Pipeline (GitHub Actions)

| Job | Runs On | Purpose |
|-----|---------|---------|
| `test` | ubuntu-24.04 | Ruff, MyPy, lint-imports, pytest (≥80% coverage) |
| `integration` | ubuntu-24.04 | DB-backed integration tests |
| `security` | ubuntu-24.04 | Gitleaks + pip-audit |
| `images` | ubuntu-24.04 | Build 3 Docker images + Trivy scan (CRITICAL/HIGH) |
| `frontend` | ubuntu-24.04 | TypeScript, ESLint, Vite build |
| `e2e` | ubuntu-24.04 | Full pipeline test with fake GitHub webhook |

All jobs must pass before merge to `main`.

---

## 📝 License

MIT License — see [LICENSE](LICENSE) for details.

---

## 🤝 Contributing

1. Fork the repo
2. Create a feature branch (`git checkout -b feat/amazing-feature`)
3. Run quality gates locally (`uv run ruff check . && uv run mypy && uv run pytest`)
4. Commit with conventional commits (`feat: add amazing feature`)
5. Push and open a PR

---

## 🙋 Support

- **Issues**: [GitHub Issues](https://github.com/Shaik-h-Umar/AI-Code-Trusted-Platform/issues)
- **Discussions**: [GitHub Discussions](https://github.com/Shaik-h-Umar/AI-Code-Trusted-Platform/discussions)

---

*Built with ❤️ for teams that take code quality seriously.*
