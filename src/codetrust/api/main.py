"""FastAPI application factory for CodeTrust."""

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from codetrust.api.routes import auth, dashboard, health, metrics, webhooks
from codetrust.config import get_settings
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
    settings = get_settings()

    app = FastAPI(
        title="CodeTrust API",
        version="0.1.0",
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
        lifespan=lifespan,
    )

    # CORS middleware for frontend dashboard
    cors_origins = [
        "http://localhost:5173",
        "http://localhost:3000",
    ]
    if settings.app_env != "production":
        cors_origins.extend(
            [
                "http://127.0.0.1:5173",
                "http://127.0.0.1:3000",
            ]
        )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["*"],
    )

    # Include routes
    app.include_router(health.router)
    app.include_router(webhooks.router)
    app.include_router(metrics.router)
    app.include_router(auth.router, prefix="/api/v1")
    app.include_router(auth.router)
    app.include_router(dashboard.router)

    return app


def run() -> None:
    """Run the API server (for use as entry point)."""
    import uvicorn

    uvicorn.run("codetrust.api.main:create_app", factory=True, host="0.0.0.0", port=8000)


app = create_app()
