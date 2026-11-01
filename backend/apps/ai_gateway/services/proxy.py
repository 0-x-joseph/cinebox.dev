import logging
from urllib.parse import unquote

from apps.ai_gateway.client import AIClient
from apps.ai_gateway.exceptions import AIGatewayError
from apps.ai_gateway.serializers import (
    AIAnalyticsExportQuerySerializer,
    AIAnalyticsQuerySerializer,
    AICoverRequestSerializer,
    AIDataExportQuerySerializer,
    AIDataImportQuerySerializer,
    AIInteractionRequestSerializer,
    AIRecommendationQuerySerializer,
    AIRecommendationRequestSerializer,
)

logger = logging.getLogger("trans")

ENDPOINTS = {
    "interactions": ("POST", True, AIInteractionRequestSerializer, None),
    "recommend/for-you": ("GET", True, None, AIRecommendationQuerySerializer),
    "recommend/by-description": (
        "POST",
        False,
        AIRecommendationRequestSerializer,
        AIRecommendationQuerySerializer,
    ),
    "recommend/by-cast": (
        "POST",
        False,
        AIRecommendationRequestSerializer,
        AIRecommendationQuerySerializer,
    ),
    "recommend/by-covers": (
        "POST",
        False,
        AICoverRequestSerializer,
        AIRecommendationQuerySerializer,
    ),
    "data/import": ("POST", True, None, AIDataImportQuerySerializer),
    "data/export": ("GET", True, None, AIDataExportQuerySerializer),
    "analytics/catalog": ("GET", True, None, AIAnalyticsQuerySerializer),
    "analytics/catalog/export": ("GET", True, None, AIAnalyticsExportQuerySerializer),
    "analytics/operations": ("GET", True, None, None),
    "analytics/overview": ("GET", True, None, None),
    "analytics/users/me": ("GET", True, None, None),
}


class AIProxyService:
    @classmethod
    def resolve(cls, path, method, user):
        clean_path = path.strip("/")
        # refuse all potential malicious paths
        if (
            unquote(clean_path) != clean_path
            or "\\" in clean_path
            or any(part in (".", "..", "") for part in clean_path.split("/"))
            or clean_path not in ENDPOINTS
        ):
            raise AIGatewayError("Not found.", 404)
        expected, authenticated, body, query = ENDPOINTS[clean_path]
        if authenticated and not user.is_authenticated:
            raise AIGatewayError("Authentication required for this AI endpoint", 401)
        if method != expected:
            raise AIGatewayError("Method not allowed.", 405, {"Allow": expected})
        return clean_path, body, query

    @classmethod
    def proxy(cls, request, path):
        path, body_serializer, query_serializer = cls.resolve(
            path, request.method, request.user
        )
        if query_serializer:
            query_serializer(data=request.query_params).is_valid(raise_exception=True)
        content_type = request.content_type or ""
        if content_type.split(";")[0].strip().lower() == "application/json":
            payload = request.data
            if body_serializer:
                body_serializer(data=payload).is_valid(raise_exception=True)
            body = {"json": payload}
        else:
            body = {"content": request.body}
        user_id = request.user.pk if request.user.is_authenticated else None
        params = [
            (key, value)
            for key, values in request.query_params.lists()
            for value in values
        ]
        try:
            return AIClient().request(
                request.method,
                path,
                user_id=user_id,
                content_type=content_type,
                params=params,
                **body,
            )
        except Exception as exc:
            logger.error(
                "AI service proxy error",
                extra={
                    "user.id": str(user_id) if user_id else None,
                    "ai_gateway.path": path,
                    "ai_gateway.method": request.method,
                    "error.type": type(exc).__name__,
                },
            )
            raise AIGatewayError() from exc
