from __future__ import annotations

import collections
import logging
import time
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from ipaddress import ip_address
from typing import Any, Callable

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

from app.core.auth import verified_user_id_from_header
from app.core.config import get_settings
from app.core.logging import (
    bind_request_context,
    current_request_id,
    reset_request_context,
)
from app.core.redaction import redact_query_string

logger = logging.getLogger("cinebox.telemetry")
HEALTH_CHECK_PATHS = {"/health/live", "/ai/health", "/health"}
SLOW_REQUEST_THRESHOLD_MS = 1000.0


def client_ip(request: Request) -> str | None:
    """Best-effort client address. The reverse proxy must overwrite forwarded headers."""
    forwarded = request.headers.get("X-Forwarded-For", "").split(",")[0].strip()
    peer = request.client.host if request.client else None
    for candidate in (forwarded, peer):
        if not candidate:
            continue
        try:
            return str(ip_address(candidate))
        except ValueError:
            continue
    return None


@dataclass
class TelemetryEvent:
    request_id: str
    timestamp: str
    method: str
    path: str
    status_code: int
    duration_ms: float
    user_id: str | None = None
    error: str | None = None


class TelemetryCollector:
    _instance: TelemetryCollector | None = None

    def __init__(self, max_history: int = 1000) -> None:
        self.max_history = max_history
        self._events: collections.deque[TelemetryEvent] = collections.deque(maxlen=max_history)
        self._rate_limit_bypassed_count: int = 0

    @classmethod
    def get_instance(cls) -> TelemetryCollector:
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def record(self, event: TelemetryEvent) -> None:
        self._events.append(event)

    def record_rate_limit_bypass(self) -> None:
        """Increment count of requests processed while rate limiting was bypassed."""
        self._rate_limit_bypassed_count += 1

    @property
    def rate_limit_bypassed_count(self) -> int:
        return self._rate_limit_bypassed_count

    def get_recent_events(self, limit: int = 50) -> list[dict[str, Any]]:
        return [asdict(e) for e in list(self._events)[-limit:]]

    def get_summary(self) -> dict[str, Any]:
        events = list(self._events)
        if not events:
            return {
                "total_requests": 0,
                "status_codes": {},
                "route_counts": {},
                "average_latency_ms": 0.0,
                "error_rate": 0.0,
                "rate_limit_bypassed_count": self._rate_limit_bypassed_count,
            }

        status_counts: dict[str, int] = {}
        route_counts: dict[str, int] = {}
        total_duration = 0.0
        error_count = 0

        for e in events:
            sc_str = str(e.status_code)
            status_counts[sc_str] = status_counts.get(sc_str, 0) + 1
            route_counts[e.path] = route_counts.get(e.path, 0) + 1
            total_duration += e.duration_ms
            if e.status_code >= 400 or e.error:
                error_count += 1

        total = len(events)
        return {
            "total_requests": total,
            "status_codes": status_counts,
            "route_counts": route_counts,
            "average_latency_ms": round(total_duration / total, 2),
            "error_rate": round(error_count / total, 4),
            "rate_limit_bypassed_count": self._rate_limit_bypassed_count,
        }

    def clear(self) -> None:
        self._events.clear()
        self._rate_limit_bypassed_count = 0



def response_bytes(response: Response) -> int | None:
    """Size of a buffered response body; None for streaming responses (e.g. chat SSE)."""
    body = getattr(response, "body", None)
    if body is None:
        return None
    try:
        return len(body)
    except Exception:
        return None


def original_url(request: Request) -> str:
    """Absolute URL with a credential-redacted query string."""
    query = redact_query_string(request.query_params)
    host = request.headers.get("host") or request.url.netloc
    base = f"{request.url.scheme}://{host}{request.url.path}"
    return f"{base}?{query}" if query else base


class TelemetryMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        if request.url.path == "/metrics":
            return await call_next(request)

        start_time = time.perf_counter()
        request_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
        req_token = current_request_id.set(request_id)

        # Propagate route + client context to every record emitted during this request.
        # Attribution comes only from a *verified* internal token. Query parameters and
        # request bodies are not authentication, so they must never be published as
        # user.id — an unverified id in an ECS field would be misleading.
        user_id = verified_user_id_from_header(
            request.headers.get("X-Internal-Auth"), get_settings()
        )

        context_token = bind_request_context(
            {
                "url.path": request.url.path,
                "http.request.method": request.method,
                "client.ip": client_ip(request),
                "user_agent.original": request.headers.get("user-agent"),
                "user.id": user_id,
            }
        )

        error_msg: str | None = None
        status_code = 500
        response_size: int | None = None
        try:
            response = await call_next(request)
            status_code = response.status_code
            response_size = response_bytes(response)
            return response
        except Exception as e:
            error_msg = str(e)
            raise
        finally:
            try:
                if not user_id:
                    user_id = getattr(request.state, "user_id", None)
                duration_ms = round((time.perf_counter() - start_time) * 1000, 2)
                event = TelemetryEvent(
                    request_id=request_id,
                    timestamp=datetime.now(timezone.utc).isoformat(),
                    method=request.method,
                    path=request.url.path,
                    status_code=status_code,
                    duration_ms=duration_ms,
                    user_id=user_id,
                    error=error_msg,
                )
                TelemetryCollector.get_instance().record(event)

                # Suppress noisy health check probes from disk/console logging
                if request.url.path not in HEALTH_CHECK_PATHS:
                    failed = event.status_code >= 400 or bool(event.error)
                    log_extra = {
                        "http.request.method": event.method,
                        "url.path": event.path,
                        "url.original": original_url(request),
                        "url.query": redact_query_string(request.query_params),
                        "url.scheme": request.url.scheme,
                        "http.version": request.scope.get("http_version"),
                        "network.protocol": "http",
                        "http.response.status_code": event.status_code,
                        "http.response.body.bytes": response_size,
                        "event.duration": int(event.duration_ms * 1_000_000),
                        "http.request.id": event.request_id,
                        "event.kind": "event",
                        "event.category": ["web"],
                        "event.type": ["access"],
                        "event.outcome": "failure" if failed else "success",
                    }
                    if event.user_id:
                        log_extra["user.id"] = event.user_id
                    if event.error:
                        log_extra["error"] = event.error

                    if event.status_code >= 500:
                        logger.error("AI Request Failed", extra=log_extra)
                    elif event.status_code >= 400 or event.error:
                        logger.warning("AI Request Rejected", extra=log_extra)
                    elif event.duration_ms > SLOW_REQUEST_THRESHOLD_MS:
                        logger.warning("Slow AI Request", extra=log_extra)
                    else:
                        logger.info("AI Request Completed", extra=log_extra)
            finally:
                current_request_id.reset(req_token)
                reset_request_context(context_token)
