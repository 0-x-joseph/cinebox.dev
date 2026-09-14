from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework import status
from django.core.cache import cache

from apps.health.services import (
    CheckStatus,
    check_cache,
    check_database,
    check_migrations,
    label,
    run_checks,
)


@api_view(["GET"])
@permission_classes([AllowAny])
def health_check(request):
    return Response(
        {"status": "healthy", "message": "API is running"},
        status=status.HTTP_200_OK,
    )


@api_view(["GET"])
@permission_classes([AllowAny])
def health_check_detailed(request):
    results = run_checks(check_database, check_cache, check_migrations)
    healthy = all(r.ok for r in results)

    payload = {
        "status": label(
            CheckStatus.HEALTHY if healthy else CheckStatus.UNHEALTHY, "health"
        ),
        "checks": {
            r.name: {
                "status": label(r.status, "health"),
                **({"detail": r.detail} if r.detail else {}),
            }
            for r in results
        },
    }
    return Response(
        payload,
        status=status.HTTP_200_OK if healthy else status.HTTP_503_SERVICE_UNAVAILABLE,
    )


@api_view(["GET"])
@permission_classes([AllowAny])
def liveness_check(request):
    return Response({"status": "live"}, status=status.HTTP_200_OK)


@api_view(["GET"])
@permission_classes([AllowAny])
def readiness_check(request):
    results = run_checks(check_database, check_cache, check_migrations)
    ready = all(r.ok for r in results)

    payload = {
        "status": label(
            CheckStatus.HEALTHY if ready else CheckStatus.UNHEALTHY, "readiness"
        ),
        "checks": {r.name: label(r.status, "readiness") for r in results},
        "details": {r.name: r.detail for r in results if r.detail},
    }
    return Response(
        payload,
        status=status.HTTP_200_OK if ready else status.HTTP_503_SERVICE_UNAVAILABLE,
    )
