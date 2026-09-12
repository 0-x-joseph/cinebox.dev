from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework import status
from django.db import OperationalError, connections

import logging

logger = logging.getLogger("trans")


# 1  TODO: Refactor and use services for each check to remove duplication of code
# for code reusability

# 2  TODO: Create metrics endpoint


@api_view(["GET"])
@permission_classes([AllowAny])
def health_check(request):
    return Response(
        {"status": "healthy", "message": "API is running"}, status=status.HTTP_200_OK
    )


@api_view(["GET"])
@permission_classes([AllowAny])
def health_check_detailed(request):
    health_status = {"status": "healthy", "checks": {}}
    try:
        db_conn = connections["default"]
        db_conn.cursor()
        health_status["checks"]["database"] = "healthy"
    except OperationalError as e:
        logger.error(f"Database health check failed: {str(e)}")
        health_status["status"] = "unhealthy"
        health_status["checks"]["database"] = "unhealthy"

    if health_status["status"] == "healthy":
        return Response(health_status, status=status.HTTP_200_OK)
    return Response(health_status, status=status.HTTP_503_SERVICE_UNAVAILABLE)


@api_view(["GET"])
@permission_classes([AllowAny])
def liveness_check(request):
    return Response({"status": "live"}, status=status.HTTP_200_OK)


@api_view(["GET"])
@permission_classes([AllowAny])
def readiness_check(request):
    """Check if application is ready to handle traffic"""
    ready = True
    checks = {}
    from django.db import connections

    try:

        db_conn = connections["default"]
        db_conn.cursor()
        checks["database"] = "ready"
    except Exception as e:
        logger.error(f"Database not ready: {str(e)}")
        checks["database"] = "not_ready"
        ready = False

    try:
        from django.db.migrations.executor import MigrationExecutor

        executor = MigrationExecutor(connections["default"])
        plan = executor.migration_plan(executor.loader.graph.leaf_nodes())
        if plan:
            checks["migrations"] = "pending"
            ready = False
        else:
            checks["migrations"] = "applied"
    except Exception as e:
        logger.error(f"Migration check failed: {str(e)}")
        checks["migrations"] = "unknown"
        ready = False

    if ready:
        return Response(
            {"status": "ready", "checks": checks}, status=status.HTTP_200_OK
        )
    else:
        return Response(
            {"status": "not_ready", "checks": checks},
            status=status.HTTP_503_SERVICE_UNAVAILABLE,
        )
