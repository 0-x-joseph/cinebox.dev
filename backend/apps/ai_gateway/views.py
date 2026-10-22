import json
import logging

import httpx
from django.conf import settings
from django.http import HttpResponse, StreamingHttpResponse
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny, IsAuthenticated

from apps.ai_gateway.token import mint_internal_ai_token

logger = logging.getLogger("trans")


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def ai_chat_relay(request):
    """
    Relays chat queries to AI service via SSE token-by-token stream.
    Mints a short-lived internal JWT and forwards it as X-Internal-Auth.
    Works seamlessly under both WSGI (runserver) and ASGI (daphne).
    """
    token = mint_internal_ai_token(request.user.id)
    headers = {
        "X-Internal-Auth": token,
        "Content-Type": "application/json",
    }
    payload = (
        request.data
        if isinstance(request.data, dict)
        else json.loads(request.body.decode("utf-8"))
    )

    # Open the upstream stream first. Connecting here means an unreachable AI
    # service produces the same clean 502 as ai_proxy_view instead of committing
    # to 200 + text/event-stream headers and then raising mid-generator, which
    # leaves the client waiting on a truncated stream until it times out.
    client = httpx.Client(timeout=60.0)
    try:
        upstream = client.stream(
            "POST",
            f"{settings.AI_SERVICE_URL}/ai/chat",
            json=payload,
            headers=headers,
        )
        upstream_resp = upstream.__enter__()
        upstream_resp.raise_for_status()
    except Exception:
        client.close()
        logger.error(
            "AI chat relay could not reach the AI service",
            exc_info=True,
            extra={"user.id": str(request.user.id)},
        )
        return HttpResponse(
            json.dumps({"detail": "AI service proxy error"}),
            status=502,
            content_type="application/json",
        )

    def event_stream():
        try:
            for chunk in upstream_resp.iter_raw():
                yield chunk
        except Exception:
            # Headers are already sent, so this cannot change the status code.
            # Log it and close cleanly; the client sees a truncated stream.
            logger.error(
                "AI chat relay stream failed",
                exc_info=True,
                extra={"user.id": str(request.user.id)},
            )
        finally:
            upstream.__exit__(None, None, None)
            client.close()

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

    media_type = (request.content_type or "").split(";")[0].strip().lower()
    if media_type == "application/json":
        body_kwargs = {"json": request.data}
    else:
        body_kwargs = {"content": request.body}

    try:
        with httpx.Client(timeout=30.0) as client:
            upstream_resp = client.request(
                method=request.method,
                url=target_url,
                params=request.GET,
                **body_kwargs,
                headers=headers,
            )
            return HttpResponse(
                content=upstream_resp.content,
                status=upstream_resp.status_code,
                content_type=upstream_resp.headers.get(
                    "content-type", "application/json"
                ),
            )
    except Exception:
        logger.error(
            "AI service proxy error",
            exc_info=True,
            extra={
                "user.id": (
                    str(request.user.id)
                    if request.user and request.user.is_authenticated
                    else None
                ),
                "ai_gateway.path": clean_path,
                "ai_gateway.method": request.method,
            },
        )
        # The exception text can carry internal host/port detail, so it is logged
        # rather than returned to the caller.
        return HttpResponse(
            json.dumps({"detail": "AI service proxy error"}),
            status=502,
            content_type="application/json",
        )
