import json
import httpx
from django.conf import settings
from django.http import StreamingHttpResponse, HttpResponse
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated, AllowAny
from apps.ai_gateway.token import mint_internal_ai_token


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def ai_chat_relay(request):
    """
    Relays chat queries to AI service via SSE token-by-token stream.
    Mints a short-lived internal JWT and forwards it as X-Internal-Auth.
    Works seamlessly under both WSGI (runserver) and ASGI (uvicorn).
    """
    token = mint_internal_ai_token(request.user.id)
    headers = {
        "X-Internal-Auth": token,
        "Content-Type": "application/json",
    }
    payload = request.data if isinstance(request.data, dict) else json.loads(request.body.decode("utf-8"))

    def event_stream():
        with httpx.Client(timeout=60.0) as client:
            with client.stream(
                "POST",
                f"{settings.AI_SERVICE_URL}/ai/chat",
                json=payload,
                headers=headers,
            ) as upstream_resp:
                for chunk in upstream_resp.iter_raw():
                    yield chunk

    return StreamingHttpResponse(event_stream(), content_type="text/event-stream")


@api_view(["GET", "POST", "PUT", "DELETE"])
@permission_classes([AllowAny])
def ai_proxy_view(request, path: str):
    """
    Universal proxy for recommendations, interactions, analytics, and data transfer.
    Injects verified X-Internal-Auth if the user is authenticated.
    """
    clean_path = path.strip("/")
    target_url = f"{settings.AI_SERVICE_URL}/ai/{clean_path}"

    headers = {}
    if request.user and request.user.is_authenticated:
        headers["X-Internal-Auth"] = mint_internal_ai_token(request.user.id)

    if "CONTENT_TYPE" in request.META:
        headers["Content-Type"] = request.META["CONTENT_TYPE"]

    identity_required = any(
        clean_path.startswith(prefix)
        for prefix in [
            "interactions",
            "recommend/for-you",
            "analytics",
            "data/export",
            "data/import",
        ]
    )
    if identity_required and (not request.user or not request.user.is_authenticated):
        return HttpResponse(
            json.dumps({"detail": "Authentication required for this AI endpoint"}),
            status=401,
            content_type="application/json",
        )

    try:
        with httpx.Client(timeout=30.0) as client:
            upstream_resp = client.request(
                method=request.method,
                url=target_url,
                params=request.GET,
                content=request.body,
                headers=headers,
            )
            return HttpResponse(
                content=upstream_resp.content,
                status=upstream_resp.status_code,
                content_type=upstream_resp.headers.get("content-type", "application/json"),
            )
    except Exception as e:
        return HttpResponse(
            json.dumps({"detail": f"AI service proxy error: {str(e)}"}),
            status=502,
            content_type="application/json",
        )
