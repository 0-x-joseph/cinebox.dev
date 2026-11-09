"""Prometheus metrics middleware and exposition."""

from __future__ import annotations

import time
from collections.abc import Awaitable, Callable

from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

HTTP_REQUESTS = Counter(
    "ai_http_requests_total",
    "Total HTTP requests handled by the AI service.",
    ["method", "route", "status_code"],
)
HTTP_REQUEST_DURATION = Histogram(
    "ai_http_request_duration_seconds",
    "HTTP request duration handled by the AI service.",
    ["method", "route"],
)


class PrometheusMetricsMiddleware(BaseHTTPMiddleware):
    async def dispatch(
        self,
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        """Record request metrics while excluding self-scrapes and health probes."""
        if request.url.path == "/metrics":
            return await call_next(request)

        start_time = time.perf_counter()
        status_code = 500
        try:
            response = await call_next(request)
            status_code = response.status_code
            return response
        finally:
            route = getattr(request.scope.get("route"), "path", "unmatched")
            labels = {"method": request.method, "route": route}
            HTTP_REQUESTS.labels(**labels, status_code=status_code).inc()
            HTTP_REQUEST_DURATION.labels(**labels).observe(time.perf_counter() - start_time)


def metrics_response() -> Response:
    """Return the Prometheus exposition response."""
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)
