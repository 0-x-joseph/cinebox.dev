from django.views.decorators.cache import never_cache
from rest_framework import status
from rest_framework.decorators import (
    api_view,
    authentication_classes,
    permission_classes,
)
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from apps.health.docs import (
    detailed_health_schema,
    health_check_schema,
    liveness_schema,
    readiness_schema,
)
from apps.health.serializers import DetailedHealthSerializer, ReadinessSerializer
from apps.health.services import HealthService


@never_cache
@health_check_schema
@api_view(["GET"])
@authentication_classes([])
@permission_classes([AllowAny])
def health_check(request):
    return Response(
        {"status": "healthy", "message": "API is running"},
        status=status.HTTP_200_OK,
    )


@never_cache
@detailed_health_schema
@api_view(["GET"])
@authentication_classes([])
@permission_classes([AllowAny])
def health_check_detailed(request):
    return _dependency_response(DetailedHealthSerializer)


@never_cache
@liveness_schema
@api_view(["GET"])
@authentication_classes([])
@permission_classes([AllowAny])
def liveness_check(request):
    return Response({"status": "live"}, status=status.HTTP_200_OK)


@never_cache
@readiness_schema
@api_view(["GET"])
@authentication_classes([])
@permission_classes([AllowAny])
def readiness_check(request):
    return _dependency_response(ReadinessSerializer)


def _dependency_response(serializer):
    report = HealthService.check_all()
    return Response(
        serializer(report).data,
        status=status.HTTP_200_OK
        if report.ready
        else status.HTTP_503_SERVICE_UNAVAILABLE,
    )
