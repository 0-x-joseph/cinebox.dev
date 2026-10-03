import asyncio
from contextlib import asynccontextmanager
import logging
from fastapi import FastAPI, Request, Response, status
from fastapi.responses import JSONResponse

from app.api.health import router as health_router
from app.api.routes.recommendations import router as recommendations_router
from app.api.routes.chat import router as chat_router
from app.api.routes.interactions import router as interactions_router
from app.api.routes.data_transfer import router as data_transfer_router
from app.api.routes.analytics import router as analytics_router
from app.core.config import get_settings
from app.core.db import get_postgres_connection, close_connection_pool
from app.core.logging import setup_logging
from app.core.prometheus import PrometheusMetricsMiddleware, metrics_response
from app.core.telemetry import TelemetryMiddleware
from app.repositories.catalog import CatalogRepository

setup_logging()
logger = logging.getLogger("cinebox.api")
settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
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
    yield
    close_connection_pool()


app = FastAPI(title=settings.app_name, version=settings.app_version, lifespan=lifespan)
app.add_middleware(PrometheusMetricsMiddleware)
app.add_middleware(TelemetryMiddleware)


@app.get("/metrics", include_in_schema=False)
def metrics() -> Response:
    return metrics_response()
    

@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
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
    return {
        "service": "ai",
        "status": "ok",
        "environment": settings.environment,
    }

