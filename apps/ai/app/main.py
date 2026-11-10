"""FastAPI application wiring and lifecycle."""

import asyncio
import logging
from contextlib import asynccontextmanager
from typing import Callable

from fastapi import FastAPI, Request, Response, status
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from app.api.health import router as health_router
from app.api.routes.analytics import router as analytics_router
from app.api.routes.chat import router as chat_router
from app.api.routes.data_transfer import router as data_transfer_router
from app.api.routes.interactions import router as interactions_router
from app.api.routes.recommendations import router as recommendations_router
from app.core.config import get_settings
from app.core.db import close_connection_pool, get_postgres_connection
from app.core.logging import setup_logging
from app.core.prometheus import PrometheusMetricsMiddleware, metrics_response
from app.core.telemetry import TelemetryMiddleware
from app.repositories.catalog import CatalogRepository
from app.services.rate_limiter import RateLimiter

setup_logging()
logger = logging.getLogger("cinebox.api")
settings = get_settings()
rate_limiter = RateLimiter(settings)


# -----------------------------------------------------------------------
# Lifecycle
# -----------------------------------------------------------------------

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialize the schema, optional model warmup and shutdown cleanup."""
    max_retries = 5
    for attempt in range(1, max_retries + 1):
        try:
            with get_postgres_connection(settings) as conn:
                CatalogRepository(conn).init_schema()
                logger.info("Database schema initialized and verified.")
                break
        except Exception as e:
            if attempt == max_retries:
                logger.warning(
                    f"Could not auto-initialize schema on startup after {max_retries} attempts: {e}"
                )
            else:
                wait_time = 2 ** (attempt - 1)
                logger.info(
                    f"Database schema init attempt {attempt} failed ({e}), retrying in {wait_time}s..."
                )
                await asyncio.sleep(wait_time)

    # Optional vision model pre-warmup if explicitly configured
    if getattr(settings, "jit_warmup_vision_model_on_startup", False):
        try:
            from app.api.routes.recommendations import get_embedder

            logger.info("Warming up CLIP vision model during lifespan startup...")
            get_embedder().load_vision_model()
            logger.info("CLIP vision model warmed up successfully.")
        except Exception as e:
            logger.warning(f"Failed to warmup CLIP vision model during startup: {e}")

    yield
    close_connection_pool()


# -----------------------------------------------------------------------
# Middleware
# -----------------------------------------------------------------------

class JitRateLimitMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        """Apply the JIT rate limit to recommendation POST routes."""
        if request.method == "POST" and request.url.path in (
            "/ai/recommend/by-cast",
            "/ai/recommend/by-covers",
            "/ai/recommend/by-description",
        ):
            client_ip = (
                request.headers.get("x-forwarded-for", "").split(",")[0].strip()
                or (request.client.host if request.client else "127.0.0.1")
            )
            limit_res = rate_limiter.check_jit_rate_limit(
                client_ip=client_ip,
                max_requests=settings.jit_rate_limit_per_minute,
                window_seconds=60,
            )
            if not limit_res.allowed:
                return JSONResponse(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    content={"detail": "Too many recommendation requests. Please retry later."},
                    headers={"Retry-After": str(limit_res.retry_after)},
                )
        return await call_next(request)


app = FastAPI(title=settings.app_name, version=settings.app_version, lifespan=lifespan)
app.add_middleware(PrometheusMetricsMiddleware)
app.add_middleware(TelemetryMiddleware)
app.add_middleware(JitRateLimitMiddleware)


# -----------------------------------------------------------------------
# Service endpoints
# -----------------------------------------------------------------------

@app.get("/metrics", include_in_schema=False)
def metrics() -> Response:
    """Expose Prometheus metrics."""
    return metrics_response()


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """Log unhandled exceptions and return a generic 500 response."""
    logger.exception(f"Unhandled server error on {request.method} {request.url.path}: {str(exc)}")
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={"detail": "Internal server error occurred. Please check service logs."},
    )


app.include_router(health_router)
app.include_router(recommendations_router)
app.include_router(chat_router)
app.include_router(interactions_router)
app.include_router(data_transfer_router)
app.include_router(analytics_router)


@app.get("/")
def read_root() -> dict[str, str]:
    """Return basic service identity and status."""
    return {
        "service": "ai",
        "status": "ok",
        "environment": settings.environment,
    }

