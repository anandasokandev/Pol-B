"""FastAPI application entry point, lifespan management, and health checks."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, status
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.router import api_v1_router
from app.core.config import settings
from app.core.exception_handlers import register_exception_handlers
from app.core.logging import get_logger, setup_logging
from app.core.middleware import setup_middleware
from app.core.redis import close_redis, get_redis, init_redis
from app.db.session import close_db_engine, get_db_session

logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """Manage application startup and graceful shutdown."""
    setup_logging(log_level=settings.LOG_LEVEL, log_format=settings.LOG_FORMAT)
    logger.info(
        "Starting application",
        extra={
            "extra_fields": {
                "app_name": settings.APP_NAME,
                "version": settings.APP_VERSION,
                "environment": settings.ENVIRONMENT,
            }
        },
    )
    await init_redis()
    try:
        yield
    finally:
        await close_redis()
        await close_db_engine()
        logger.info("Application shutdown complete.")


def create_application() -> FastAPI:
    """Create and configure the FastAPI application instance."""
    app = FastAPI(
        title=settings.APP_NAME,
        version=settings.APP_VERSION,
        debug=settings.DEBUG,
        docs_url="/docs" if not settings.is_production else None,
        redoc_url="/redoc" if not settings.is_production else None,
        openapi_url="/openapi.json" if not settings.is_production else None,
        lifespan=lifespan,
    )

    setup_middleware(app, settings)
    register_exception_handlers(app)

    app.include_router(api_v1_router, prefix=settings.API_V1_PREFIX)

    @app.get("/health/live", tags=["Health"], summary="Liveness probe")
    async def health_live() -> dict[str, str]:
        """Verify that the application process is running."""
        return {"status": "alive"}

    @app.get("/health/ready", tags=["Health"], summary="Readiness probe")
    @app.get(
        f"{settings.API_V1_PREFIX}/health/ready",
        tags=["Health"],
        summary="Readiness probe (API v1)",
    )
    async def health_ready(
        session: AsyncSession = Depends(get_db_session),
    ) -> JSONResponse:
        """Verify connectivity to PostgreSQL and optional Redis."""
        try:
            await session.execute(text("SELECT 1"))
            redis_client = get_redis()
            if redis_client is not None:
                await redis_client.ping()
        except Exception:
            logger.error("Readiness check failed.")
            return JSONResponse(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                content={"status": "unavailable"},
            )
        return JSONResponse(
            status_code=status.HTTP_200_OK,
            content={"status": "ready"},
        )

    return app


app = create_application()
