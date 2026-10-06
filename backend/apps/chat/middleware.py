"""JWT authentication for WebSocket connections.

The access token travels in the ``access-token`` HttpOnly cookie -- the same
cookie the REST API uses -- never in the handshake itself. Browsers attach
cookies to the WebSocket upgrade automatically, so JavaScript never touches the
token, and there is nothing to leak into logs.
"""

import logging
from http.cookies import SimpleCookie
from ipaddress import ip_address

from channels.db import database_sync_to_async
from django.contrib.auth import get_user_model
from dj_rest_auth.app_settings import api_settings
from rest_framework_simplejwt.exceptions import InvalidToken, TokenError
from rest_framework_simplejwt.tokens import AccessToken

logger = logging.getLogger("trans")

CLOSE_UNAUTHORIZED = 4401


def extract_ws_token(scope) -> str | None:
    raw = _header(scope, b"cookie")
    if not raw:
        return None
    try:
        jar = SimpleCookie(raw)
    except Exception:
        return None
    morsel = jar.get(api_settings.JWT_AUTH_COOKIE)
    if morsel is None:
        return None
    token = morsel.value.strip()
    return token or None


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
    """Resolves ``scope["user"]`` from the cookie JWT, else closes 4401."""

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

        user = await _get_user(extract_ws_token(scope))
        if user is None:
            logger.info(
                "websocket auth rejected: missing or invalid cookie",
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
    "JWTAuthMiddleware",
    "JWTAuthMiddlewareStack",
    "extract_ws_token",
]
