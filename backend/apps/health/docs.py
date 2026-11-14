from drf_spectacular.utils import OpenApiResponse, extend_schema, inline_serializer
from rest_framework import serializers

from apps.health.serializers import (
    BasicHealthSerializer,
    DetailedHealthSerializer,
    LivenessSerializer,
    ReadinessSerializer,
)

TAGS = ["Health"]
DEPENDENCIES = (
    "Checks the database (SELECT 1), cache/Celery/Channels Redis instances (PING), "
    "and the AI service (/ai/health). All are required for readiness. An AI "
    "response of 200/degraded remains available and includes diagnostic detail. "
    "Probes use short I/O timeouts. Responses must not be cached."
)


def _response(name, payload, *, failed=False):
    return inline_serializer(
        name=name,
        fields={
            "success": serializers.BooleanField(),
            "status_code": serializers.IntegerField(),
            "message": serializers.CharField(),
            "data": serializers.JSONField(allow_null=True) if failed else payload,
            "errors": payload if failed else serializers.JSONField(allow_null=True),
            "meta": serializers.DictField(),
        },
    )


health_check_schema = extend_schema(
    tags=TAGS,
    auth=[],
    summary="Check API availability",
    description="Dependency-free availability response. Responses must not be cached.",
    responses={200: _response("BasicHealthResponse", BasicHealthSerializer())},
)

liveness_schema = extend_schema(
    tags=TAGS,
    auth=[],
    summary="Check process liveness",
    description=(
        "Dependency-free liveness response. Ignores authentication credentials and "
        "issues the CSRF cookie used by browser clients. Responses must not be cached."
    ),
    responses={200: _response("LivenessResponse", LivenessSerializer())},
)

readiness_schema = extend_schema(
    tags=TAGS,
    auth=[],
    summary="Check API readiness",
    description=DEPENDENCIES,
    responses={
        200: _response("ReadinessResponse", ReadinessSerializer()),
        503: OpenApiResponse(
            _response("ReadinessFailureResponse", ReadinessSerializer(), failed=True),
            description="A required dependency is unavailable; checks are in errors.",
        ),
    },
)

detailed_health_schema = extend_schema(
    tags=TAGS,
    auth=[],
    summary="Inspect dependency health",
    description=DEPENDENCIES,
    responses={
        200: _response("DetailedHealthResponse", DetailedHealthSerializer()),
        503: OpenApiResponse(
            _response(
                "DetailedHealthFailureResponse", DetailedHealthSerializer(), failed=True
            ),
            description="A required dependency is unavailable; checks are in errors.",
        ),
    },
)
