from fastapi import APIRouter

from app.core.config import get_settings


router = APIRouter(prefix="/health", tags=["health"])


@router.get("/live")
def live() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/ready")
def ready() -> dict[str, str]:
    settings = get_settings()
    return {
        "status": "ready",
        "environment": settings.environment,
    }
