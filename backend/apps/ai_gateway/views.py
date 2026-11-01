from asgiref.sync import async_to_sync
from django.core.handlers.asgi import ASGIRequest
from django.http import HttpResponse, JsonResponse, StreamingHttpResponse
from rest_framework.decorators import (
    api_view,
    content_negotiation_class,
    permission_classes,
)
from rest_framework.permissions import AllowAny, IsAuthenticated

from apps.ai_gateway.docs import (
    ai_by_cast_schema,
    ai_by_covers_schema,
    ai_by_description_schema,
    ai_catalog_export_schema,
    ai_catalog_schema,
    ai_chat_schema,
    ai_data_export_schema,
    ai_data_import_schema,
    ai_for_you_schema,
    ai_interaction_schema,
    ai_operations_schema,
    ai_overview_schema,
    ai_proxy_schema,
    ai_user_analytics_schema,
)
from apps.ai_gateway.exceptions import AIGatewayError
from apps.ai_gateway.negotiation import AIContentNegotiation
from apps.ai_gateway.serializers import AIChatRequestSerializer
from apps.ai_gateway.services.chat import AIChatService
from apps.ai_gateway.services.proxy import AIProxyService

RESPONSE_HEADERS = ("Content-Disposition", "Retry-After")


def _gateway_error(exc):
    return JsonResponse(
        {"detail": exc.detail}, status=exc.status_code, headers=exc.headers
    )


def _proxy(request, path):
    try:
        upstream = AIProxyService.proxy(request, path)
    except AIGatewayError as exc:
        return _gateway_error(exc)
    headers = {
        name: upstream.headers[name]
        for name in RESPONSE_HEADERS
        if name in upstream.headers
    }
    response = HttpResponse(
        upstream.content,
        status=upstream.status_code,
        content_type=upstream.headers.get("content-type", "application/json"),
        headers=headers,
    )
    if request.user.is_authenticated:
        response["Cache-Control"] = "private, no-store"
    return response


@ai_chat_schema
@api_view(["POST"])
@content_negotiation_class(AIContentNegotiation)
@permission_classes([IsAuthenticated])
def ai_chat_relay(request):
    serializer = AIChatRequestSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    payload = {**request.data, **serializer.validated_data}
    try:
        if isinstance(request._request, ASGIRequest):
            stream = async_to_sync(AIChatService.aopen)(request.user.pk, payload)
        else:
            stream = AIChatService.open(request.user.pk, payload)
    except AIGatewayError as exc:
        return _gateway_error(exc)
    try:
        return StreamingHttpResponse(
            stream,
            content_type="text/event-stream",
            headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
        )
    except BaseException:
        if isinstance(request._request, ASGIRequest):
            async_to_sync(stream.aclose)()
        else:
            stream.close()
        raise


@ai_interaction_schema
@api_view(["POST"])
@content_negotiation_class(AIContentNegotiation)
@permission_classes([IsAuthenticated])
def ai_interaction(request):
    return _proxy(request, "interactions")


@ai_for_you_schema
@api_view(["GET"])
@content_negotiation_class(AIContentNegotiation)
@permission_classes([IsAuthenticated])
def ai_for_you(request):
    return _proxy(request, "recommend/for-you")


@ai_by_description_schema
@api_view(["POST"])
@content_negotiation_class(AIContentNegotiation)
@permission_classes([AllowAny])
def ai_by_description(request):
    return _proxy(request, "recommend/by-description")


@ai_by_cast_schema
@api_view(["POST"])
@content_negotiation_class(AIContentNegotiation)
@permission_classes([AllowAny])
def ai_by_cast(request):
    return _proxy(request, "recommend/by-cast")


@ai_by_covers_schema
@api_view(["POST"])
@content_negotiation_class(AIContentNegotiation)
@permission_classes([AllowAny])
def ai_by_covers(request):
    return _proxy(request, "recommend/by-covers")


@ai_data_import_schema
@api_view(["POST"])
@content_negotiation_class(AIContentNegotiation)
@permission_classes([IsAuthenticated])
def ai_data_import(request):
    return _proxy(request, "data/import")


@ai_data_export_schema
@api_view(["GET"])
@content_negotiation_class(AIContentNegotiation)
@permission_classes([IsAuthenticated])
def ai_data_export(request):
    return _proxy(request, "data/export")


@ai_catalog_schema
@api_view(["GET"])
@content_negotiation_class(AIContentNegotiation)
@permission_classes([IsAuthenticated])
def ai_catalog(request):
    return _proxy(request, "analytics/catalog")


@ai_catalog_export_schema
@api_view(["GET"])
@content_negotiation_class(AIContentNegotiation)
@permission_classes([IsAuthenticated])
def ai_catalog_export(request):
    return _proxy(request, "analytics/catalog/export")


@ai_operations_schema
@api_view(["GET"])
@content_negotiation_class(AIContentNegotiation)
@permission_classes([IsAuthenticated])
def ai_operations(request):
    return _proxy(request, "analytics/operations")


@ai_overview_schema
@api_view(["GET"])
@content_negotiation_class(AIContentNegotiation)
@permission_classes([IsAuthenticated])
def ai_overview(request):
    return _proxy(request, "analytics/overview")


@ai_user_analytics_schema
@api_view(["GET"])
@content_negotiation_class(AIContentNegotiation)
@permission_classes([IsAuthenticated])
def ai_user_analytics(request):
    return _proxy(request, "analytics/users/me")


@ai_proxy_schema
@api_view(["GET", "POST", "PUT", "DELETE"])
@content_negotiation_class(AIContentNegotiation)
@permission_classes([AllowAny])
def ai_proxy_view(request, path):
    return _proxy(request, path)
