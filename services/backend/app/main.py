from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app.config import get_settings
from app.database import get_engine
from app.errors import register_error_handlers
from app.logging_config import configure_logging
from app.routers import analysis, repositories


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings = get_settings()
    configure_logging(settings.log_level)
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=settings.app_name,
        version="1.0.0",
        description="AI-Powered Git Repository Intelligence and Code Quality Platform API",
        lifespan=lifespan,
    )

    origins = settings.cors_origin_list
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins or ["*"],
        allow_credentials=bool(origins),
        allow_methods=["*"],
        allow_headers=["*"],
    )

    register_error_handlers(app)
    app.include_router(repositories.router)
    app.include_router(analysis.router)

    @app.get("/health", tags=["system"])
    def health() -> dict[str, str]:
        db_status = "ok"
        try:
            with get_engine().connect() as conn:
                conn.execute(text("SELECT 1"))
        except Exception as exc:
            db_status = f"error: {type(exc).__name__}"
        return {
            "status": "ok" if db_status == "ok" else "degraded",
            "service": "bugify-backend",
            "version": "1.0.0",
            "database": db_status,
            "environment": settings.app_env,
        }

    return app


app = create_app()
