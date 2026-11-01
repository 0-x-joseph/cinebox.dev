from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiResponse, extend_schema

from apps.ai_gateway.serializers import (
    AIAnalyticsExportQuerySerializer,
    AIAnalyticsQuerySerializer,
    AIChatRequestSerializer,
    AICoverRequestSerializer,
    AIDataExportQuerySerializer,
    AIDataImportQuerySerializer,
    AIImportResponseSerializer,
    AIInteractionRequestSerializer,
    AIInteractionResponseSerializer,
    AIRecommendationQuerySerializer,
    AIRecommendationRequestSerializer,
    AIRecommendationResponseSerializer,
)

TAGS = ["AI gateway"]
ERROR = OpenApiResponse(
    OpenApiTypes.OBJECT,
    description=(
        "A safe gateway error or an upstream rejection. Gateway validation and "
        "authentication failures use the standard JSON envelope; forwarded "
        "upstream errors retain their original JSON shape."
    ),
)
ERRORS = {
    400: ERROR,
    401: ERROR,
    403: ERROR,
    404: ERROR,
    405: ERROR,
    415: ERROR,
    422: ERROR,
    429: ERROR,
    502: ERROR,
    500: ERROR,
}


def _proxy_schema(
    name, summary, *, request=None, query=None, response=OpenApiTypes.OBJECT, status=200
):
    return extend_schema(
        operation_id=name,
        tags=TAGS,
        summary=summary,
        description=(
            "Proxies the AI service without adding a JSON envelope. Successful "
            "response bodies and upstream status codes are preserved. Identity "
            "comes only from the authenticated caller's internal JWT, never "
            "from body/query user_id values or caller-supplied internal headers."
        ),
        request=request,
        parameters=[query] if query else [],
        responses={status: response, **ERRORS},
    )


ai_chat_schema = extend_schema(
    operation_id="ai_chat_stream",
    tags=TAGS,
    summary="Stream an authenticated AI conversation",
    description=(
        "Returns the AI service's SSE events incrementally, without a JSON "
        "envelope. Supports cookie/JWT authentication and cookie CSRF checks. "
        "conversation_id is an optional UUID; message must not be blank. "
        "Connection failures return a safe 502 before streaming starts. Once "
        "streaming starts, transport failures close the stream without changing "
        "its status or inventing extra SSE events. Rate limits return 429. "
        "Responses are not cached or buffered by the gateway."
    ),
    request=AIChatRequestSerializer,
    responses={(200, "text/event-stream"): OpenApiTypes.STR, **ERRORS},
)
ai_interaction_schema = _proxy_schema(
    "ai_interaction_create",
    "Record an authenticated AI interaction",
    request=AIInteractionRequestSerializer,
    response=AIInteractionResponseSerializer,
    status=201,
)
ai_for_you_schema = _proxy_schema(
    "ai_recommend_for_you",
    "Get personalized recommendations",
    query=AIRecommendationQuerySerializer,
    response=AIRecommendationResponseSerializer,
)
ai_by_description_schema = _proxy_schema(
    "ai_recommend_by_description",
    "Recommend titles by description",
    request=AIRecommendationRequestSerializer,
    query=AIRecommendationQuerySerializer,
    response=AIRecommendationResponseSerializer,
)
ai_by_cast_schema = _proxy_schema(
    "ai_recommend_by_cast",
    "Recommend titles by cast",
    request=AIRecommendationRequestSerializer,
    query=AIRecommendationQuerySerializer,
    response=AIRecommendationResponseSerializer,
)
ai_by_covers_schema = _proxy_schema(
    "ai_recommend_by_covers",
    "Recommend titles from one to three distinct covers",
    request=AICoverRequestSerializer,
    query=AIRecommendationQuerySerializer,
    response=AIRecommendationResponseSerializer,
)
ai_data_import_schema = _proxy_schema(
    "ai_data_import",
    "Import the caller's AI interactions and conversations",
    query=AIDataImportQuerySerializer,
    request={
        "application/json": OpenApiTypes.ANY,
        "text/csv": OpenApiTypes.STR,
        "application/xml": OpenApiTypes.STR,
        "multipart/form-data": OpenApiTypes.BINARY,
    },
    response=AIImportResponseSerializer,
)
ai_data_export_schema = extend_schema(
    operation_id="ai_data_export",
    tags=TAGS,
    summary="Export the caller's AI data",
    description=(
        "Downloads the caller's AI data as JSON, CSV, or XML without a JSON envelope."
    ),
    request=None,
    parameters=[AIDataExportQuerySerializer],
    responses={
        (200, "application/json"): OpenApiTypes.BINARY,
        (200, "text/csv"): OpenApiTypes.BINARY,
        (200, "application/xml"): OpenApiTypes.BINARY,
        **ERRORS,
    },
)
ai_catalog_schema = _proxy_schema(
    "ai_analytics_catalog",
    "Get catalog analytics",
    query=AIAnalyticsQuerySerializer,
)
ai_catalog_export_schema = extend_schema(
    operation_id="ai_analytics_catalog_export",
    tags=TAGS,
    summary="Download catalog analytics",
    request=None,
    parameters=[AIAnalyticsExportQuerySerializer],
    responses={
        (200, "application/json"): OpenApiTypes.BINARY,
        (200, "text/csv"): OpenApiTypes.BINARY,
        **ERRORS,
    },
)
ai_operations_schema = _proxy_schema(
    "ai_analytics_operations", "Get AI operational analytics"
)
ai_overview_schema = _proxy_schema("ai_analytics_overview", "Get AI analytics overview")
ai_user_analytics_schema = _proxy_schema(
    "ai_analytics_me", "Get the caller's AI taste profile"
)
ai_proxy_schema = extend_schema(exclude=True)
