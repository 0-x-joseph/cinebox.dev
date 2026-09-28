"""JWT authentication for WebSocket connections.

The access token travels in the ``Sec-WebSocket-Protocol`` header, never in
the query string: query strings end up verbatim in proxy access logs, which
would leak tokens. Two client formats are accepted::

    Sec-WebSocket-Protocol: jwt, <access_token>
    Sec-WebSocket-Protocol: jwt.<access_token>

Any ``?token=`` / ``?access…`` query parameter is rejected outright (the
value is never logged).
"""

import logging
from ipaddress import ip_address

from channels.db import database_sync_to_async
from django.contrib.auth import get_user_model
from rest_framework_simplejwt.exceptions import InvalidToken, TokenError
from rest_framework_simplejwt.tokens import AccessToken

logger = logging.getLogger("trans")

WS_AUTH_SUBPROTOCOL = "jwt"

CLOSE_UNAUTHORIZED = 4401


def extract_ws_token(subprotocols) -> tuple[str | None, bool]:
    protos = [p for p in (subprotocols or []) if isinstance(p, str)]
    offered = WS_AUTH_SUBPROTOCOL in protos
    if offered:
        idx = protos.index(WS_AUTH_SUBPROTOCOL)
        if idx + 1 < len(protos) and protos[idx + 1] != WS_AUTH_SUBPROTOCOL:
            return protos[idx + 1], True
    for proto in protos:
        if proto.startswith(WS_AUTH_SUBPROTOCOL + ".") and len(proto) > 4:
            return proto[4:], True
    return None, offered


def _query_has_credentials(query_string: bytes) -> bool:
    qs = (query_string or b"").decode("latin-1").lower()
    return "token" in qs or "access" in qs


def _header(scope, name: bytes) -> str | None:
    """An ASGI request header as text, or ``None`` if absent.

    ASGI hands headers over as raw lowercase byte pairs, so a plain dict lookup
    is not enough.
    """
    for key, value in scope.get("headers", []):
        if key == name:
            return value.decode("latin-1")
    return None


def _client_ip(scope) -> str | None:
    forwarded = _header(scope, b"x-forwarded-for")
    peer = scope.get("client")
    for address in (
        forwarded.split(",")[0].strip() if forwarded else None,
        peer[0] if peer else None,
    ):
        try:
            return str(ip_address(address))
        except ValueError:
            continue
    return None


@database_sync_to_async
def _get_user(token: str):
    try:
        validated = AccessToken(token)
    except (TokenError, InvalidToken, Exception):
        return None
    user_id = validated.get("user_id")
    if user_id is None:
        return None
    User = get_user_model()
    try:
        user = User.objects.filter(pk=user_id, is_active=True).first()
    except Exception:
        return None
    return user


class JWTAuthMiddleware:
    """Resolves ``scope["user"]`` from the subprotocol JWT, else closes 4401."""

    def __init__(self, inner):
        self.inner = inner

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "websocket":
            return await self.inner(scope, receive, send)

        if _query_has_credentials(scope.get("query_string", b"")):
            logger.warning(
                "websocket auth rejected: credentials in query string",
                extra={
                    "client.ip": _client_ip(scope),
                    "user_agent.original": _header(scope, b"user-agent"),
                },
            )
            await self._reject(receive, send)
            return

        token, _offered = extract_ws_token(scope.get("subprotocols"))
        user = await _get_user(token) if token else None
        if user is None:
            logger.info(
                "websocket auth rejected: missing or invalid token",
                extra={"client.ip": _client_ip(scope)},
            )
            await self._reject(receive, send)
            return

        scope["user"] = user
        scope["user_id"] = user.id
        return await self.inner(scope, receive, send)

    async def _reject(self, receive, send):
        try:
            message = await receive()
        except Exception:
            return
        if message.get("type") == "websocket.connect":
            await send({"type": "websocket.close", "code": CLOSE_UNAUTHORIZED})


def JWTAuthMiddlewareStack(inner):
    """Convenience wrapper mirroring channels' AuthMiddlewareStack."""
    return JWTAuthMiddleware(inner)


__all__ = [
    "CLOSE_UNAUTHORIZED",
    "WS_AUTH_SUBPROTOCOL",
    "JWTAuthMiddleware",
    "JWTAuthMiddlewareStack",
    "extract_ws_token",
]
