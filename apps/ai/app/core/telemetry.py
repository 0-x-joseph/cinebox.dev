"""Request telemetry, access logging and metrics collection."""

from __future__ import annotations

import collections
import logging
import sys
import time
import traceback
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
from app.core.logging import bind_request_context, reset_request_context
from app.core.redaction import redact_query_string

logger = logging.getLogger("cinebox.telemetry")
HEALTH_CHECK_PATHS = {"/health/live", "/health/ready", "/ai/health", "/health"}
SLOW_REQUEST_THRESHOLD_NS = 1_000_000_000


# -----------------------------------------------------------------------
# HTTP helpers
# -----------------------------------------------------------------------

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


# -----------------------------------------------------------------------
# Models
# -----------------------------------------------------------------------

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


# -----------------------------------------------------------------------
# Collector
# -----------------------------------------------------------------------

class TelemetryCollector:
    _instance: TelemetryCollector | None = None

    def __init__(self, max_history: int = 1000) -> None:
        self.max_history = max_history
        self._events: collections.deque[TelemetryEvent] = collections.deque(maxlen=max_history)
        self._rate_limit_bypassed_count: int = 0

    @classmethod
    def get_instance(cls) -> TelemetryCollector:
        """Return the process-wide telemetry collector."""
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def record(self, event: TelemetryEvent) -> None:
        """Append one request event to the bounded history."""
        self._events.append(event)

    def record_rate_limit_bypass(self) -> None:
        """Increment count of requests processed while rate limiting was bypassed."""
        self._rate_limit_bypassed_count += 1

    @property
    def rate_limit_bypassed_count(self) -> int:
        """Number of requests processed while rate limiting was bypassed."""
        return self._rate_limit_bypassed_count

    def get_recent_events(self, limit: int = 50) -> list[dict[str, Any]]:
        """Return recent request events as dictionaries."""
        return [asdict(e) for e in list(self._events)[-limit:]]

    def get_summary(self) -> dict[str, Any]:
        """Return aggregate request counts, latency and error rate."""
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
        """Reset collected events and bypass counters."""
        self._events.clear()
        self._rate_limit_bypassed_count = 0



def response_bytes(response: Response) -> int | None:
    """Size of a buffered response body; None for streaming responses (e.g. chat SSE)."""
    body = getattr(response, "body", None)
    if body is not None:
        try:
            return len(body)
        except Exception:
            pass

    # BaseHTTPMiddleware hands back a streaming wrapper without ``body`` even for
    # buffered endpoints; their content length is still available in the headers.
    content_length = response.headers.get("content-length")
    if content_length is not None:
        try:
            return int(content_length)
        except ValueError:
            pass
    return None


def original_url(request: Request) -> str:
    """Absolute URL with a credential-redacted query string."""
    query = redact_query_string(request.query_params)
    host = request.headers.get("host") or request.url.netloc
    base = f"{request.url.scheme}://{host}{request.url.path}"
    return f"{base}?{query}" if query else base


# -----------------------------------------------------------------------
# Middleware
# -----------------------------------------------------------------------

class TelemetryMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        """Time a request, bind log context and emit its access event."""
        if request.url.path == "/metrics":
            return await call_next(request)

        start_time_ns = time.perf_counter_ns()
        request_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())

        # Propagate route + client context to every record emitted during this request.
        # Attribution comes only from a *verified* internal token. Query parameters and
        # request bodies are not authentication, so they must never be published as
        # user.id — an unverified id in an ECS field would be misleading.
        user_id = verified_user_id_from_header(
            request.headers.get("X-Internal-Auth"), get_settings()
        )

        context_token = bind_request_context(
            {
                "http.request.id": request_id,
                "url.path": request.url.path,
                "http.request.method": request.method,
                "client.ip": client_ip(request),
                "user_agent.original": request.headers.get("user-agent"),
                "user.id": user_id,
            }
        )

        error_msg: str | None = None
        exc_info = None
        status_code = 500
        response_size: int | None = None
        try:
            response = await call_next(request)
            status_code = response.status_code
            response_size = response_bytes(response)
            return response
        except Exception as e:
            error_msg = str(e)
            exc_info = sys.exc_info()
            raise
        finally:
            try:
                if not user_id:
                    user_id = getattr(request.state, "user_id", None)
                duration_ns = time.perf_counter_ns() - start_time_ns
                duration_ms = round(duration_ns / 1_000_000, 2)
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
                        "event.duration": duration_ns,
                        "http.request.id": event.request_id,
                        "event.kind": "event",
                        "event.category": ["web"],
                        "event.type": ["access"],
                        "event.outcome": "failure" if failed else "success",
                    }
                    if event.user_id:
                        log_extra["user.id"] = event.user_id
                    if exc_info is not None:
                        exc_type, exc_value, _ = exc_info
                        log_extra["error.type"] = (
                            exc_type.__name__ if exc_type else "Exception"
                        )
                        log_extra["error.message"] = (
                            str(exc_value) if exc_value else event.error
                        )
                        log_extra["error.stack_trace"] = "".join(
                            traceback.format_exception(*exc_info)
                        )

                    if event.status_code >= 500:
                        logger.error("AI Request Failed", extra=log_extra)
                    elif event.status_code >= 400 or event.error:
                        logger.warning("AI Request Rejected", extra=log_extra)
                    else:
                        logger.info("AI Request Completed", extra=log_extra)

                    # Slow requests are reported separately, as the backend does,
                    # so the access event keeps one record per request.
                    if duration_ns > SLOW_REQUEST_THRESHOLD_NS:
                        logger.warning(
                            "Slow AI Request",
                            extra={
                                "event.duration": duration_ns,
                                "http.response.status_code": event.status_code,
                            },
                        )
            finally:
                reset_request_context(context_token)
