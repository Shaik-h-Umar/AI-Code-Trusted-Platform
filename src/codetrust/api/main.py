"""FastAPI application factory for CodeTrust."""

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from codetrust.api.routes import health, metrics, webhooks
from codetrust.db import close_db, init_db
from codetrust.observability.logging import configure_logging


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """Application lifespan handler."""
    # Startup
    configure_logging()
    init_db()
    yield
    # Shutdown
    close_db()


def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""
    app = FastAPI(
        title="CodeTrust API",
        version="0.1.0",
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
        lifespan=lifespan,
    )

    # Include routes
    app.include_router(health.router)
    app.include_router(webhooks.router)
    app.include_router(metrics.router)

    return app


def run() -> None:
    """Run the API server (for use as entry point)."""
    import uvicorn

    uvicorn.run("codetrust.api.main:create_app", factory=True, host="0.0.0.0", port=8000)


app = create_app()
