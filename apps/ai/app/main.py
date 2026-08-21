from fastapi import FastAPI

from app.api.health import router as health_router
from app.api.routes.recommendations import router as recommendations_router
from app.api.routes.chat import router as chat_router
from app.api.routes.interactions import router as interactions_router
from app.api.routes.data_transfer import router as data_transfer_router
from app.core.config import get_settings
from app.core.telemetry import TelemetryMiddleware

settings = get_settings()

app = FastAPI(title=settings.app_name, version=settings.app_version)
app.add_middleware(TelemetryMiddleware)

app.include_router(health_router)
app.include_router(recommendations_router)
app.include_router(chat_router)
app.include_router(interactions_router)
app.include_router(data_transfer_router)


@app.get("/")
def read_root() -> dict[str, str]:
    return {
        "service": "ai",
        "status": "ok",
        "environment": settings.environment,
    }
