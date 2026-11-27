# syntax=docker/dockerfile:1.7
FROM docker.io/library/python:3.12-slim-bookworm

ENV PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

# Install runtime dependencies and apply security updates
RUN apt-get update && apt-get upgrade -y && apt-get install -y --no-install-recommends \
    ca-certificates \
    libpq5 \
    && rm -rf /var/lib/apt/lists/*

# Create non-root user
RUN useradd --uid 10001 --create-home --home-dir /home/app --shell /usr/sbin/nologin app

WORKDIR /app

# Install Python dependencies with uv for better caching
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

# Copy dependency files and workspace packages
COPY pyproject.toml uv.lock ./
COPY packages/ct-agent ./packages/ct-agent

# Install dependencies
RUN uv sync --frozen --no-dev

# Copy application code
COPY src/codetrust ./src/codetrust

# Ensure correct ownership
RUN chown -R app:app /app

USER 10001:10001

EXPOSE 8000

ENTRYPOINT ["uv", "run", "codetrust-api"]