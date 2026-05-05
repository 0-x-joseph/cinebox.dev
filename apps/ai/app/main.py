from fastapi import FastAPI

from app.core.config import get_settings

settings = get_settings()

app = FastAPI(title=settings.app_name, version=settings.app_version)


@app.get("/")
def read_root() -> dict[str, str]:
    return {
        "service": "ai",
        "status": "ok",
        "environment": settings.environment,
    }
