from typing import Any

from fastapi import APIRouter, HTTPException, Response, status

from app.core.config import get_settings
from app.core.db import get_postgres_connection
from app.services.rate_limiter import RateLimiter

router = APIRouter(tags=["health"])


@router.get("/health/live")
def live() -> dict[str, str]:
    """Quick liveness probe indicating process is running."""
    return {"status": "ok"}


@router.get("/health/ready")
@router.get("/ai/health")
def health_check(response: Response) -> dict[str, Any]:
    """
    Readiness & diagnostics endpoint.
    - Database (Postgres + pgvector) is critical: returns 503 if unreachable.
    - Redis (rate limiting) is non-critical: reports 'degraded' (200 OK) if unreachable.
    """
    settings = get_settings()
    dependencies: dict[str, str] = {}
    is_healthy = True
    is_degraded = False

    # 1. Check PostgreSQL connection & vector extension
    try:
        with get_postgres_connection(settings) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 1")
                # Also verify pgvector extension exists
                cur.execute("SELECT 1 FROM pg_extension WHERE extname = 'vector'")
                has_vector = cur.fetchone() is not None
                dependencies["database"] = "ok" if has_vector else "vector_extension_missing"
    except Exception as e:
        dependencies["database"] = f"error: {str(e)}"
        is_healthy = False

    # 2. Check Redis (non-critical)
    try:
        limiter = RateLimiter(settings)
        if limiter.ping():
            dependencies["redis"] = "ok"
        else:
            dependencies["redis"] = "unreachable"
            is_degraded = True
    except Exception:
        dependencies["redis"] = "unreachable"
        is_degraded = True

    if not is_healthy:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "status": "unhealthy",
                "dependencies": dependencies,
                "environment": settings.environment,
            },
        )

    overall_status = "degraded" if is_degraded else "healthy"
    return {
        "status": overall_status,
        "dependencies": dependencies,
        "mode": "rate_limiting_bypassed" if is_degraded else "normal",
        "environment": settings.environment,
    }

