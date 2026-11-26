"""FastAPI application factory for CodeTrust."""

from typing import Any

from fastapi import FastAPI

from codetrust.db import close_db, init_db


def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""
    app = FastAPI(
        title="CodeTrust API",
        version="0.1.0",
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
    )

    @app.on_event("startup")
    async def startup() -> None:
        init_db()

    @app.on_event("shutdown")
    async def shutdown() -> None:
        close_db()

    @app.get("/healthz")
    async def healthz() -> dict[str, Any]:
        return {"status": "ok", "version": "0.1.0"}

    @app.get("/readyz")
    async def readyz() -> dict[str, Any]:
        return {"status": "ready", "checks": {}}

    return app


def run() -> None:
    """Run the API server (for use as entry point)."""
    import uvicorn

    uvicorn.run("codetrust.api.main:create_app", factory=True, host="0.0.0.0", port=8000)


app = create_app()
