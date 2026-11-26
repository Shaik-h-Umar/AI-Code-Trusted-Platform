# syntax=docker/dockerfile:1.7
# Multi-stage build for CodeTrust API + Worker image
# Runs as non-root UID 10000:10000

# ---- Build stage ----
FROM docker.io/library/python:3.12-slim-bookworm AS builder

ENV PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    UV_VERSION=0.5.11

# Install uv
RUN pip install --no-cache-dir "uv==${UV_VERSION}"

# Set work directory
WORKDIR /app

# Copy workspace files for dependency resolution
COPY pyproject.toml uv.lock ./
COPY packages/ct-agent/pyproject.toml packages/ct-agent/

# Create virtual environment and install dependencies
RUN uv sync --frozen --no-dev --no-install-project --python 3.12

# Copy source code
COPY src/ src/
COPY packages/ct-agent/src/ packages/ct-agent/src/

# Install the project packages
RUN uv pip install --no-deps -e . -e packages/ct-agent

# ---- Runtime stage ----
FROM docker.io/library/python:3.12-slim-bookworm AS runtime

# Create non-root user and group
RUN groupadd --gid 10000 codetrust && \
    useradd --uid 10000 --gid 10000 --create-home --home-dir /home/codetrust --shell /usr/sbin/nologin codetrust

# Install runtime dependencies only
RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates \
    git \
    && rm -rf /var/lib/apt/lists/*

# Copy virtual environment from builder
COPY --from=builder /app/.venv /app/.venv

# Set PATH to use the virtual environment
ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONPATH="/app/src:/app/packages/ct-agent/src" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

# Set working directory
WORKDIR /app

# Switch to non-root user
USER 10000:10000

# Default command (overridden in docker-compose)
CMD ["codetrust-api"]