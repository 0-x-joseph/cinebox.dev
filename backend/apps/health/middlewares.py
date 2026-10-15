import logging
import time
import uuid
from urllib.parse import urlencode

from asgiref.sync import iscoroutinefunction, markcoroutinefunction
from django.core.exceptions import DisallowedHost
from django.utils.deprecation import MiddlewareMixin

from core.logging import request_context

logger = logging.getLogger("trans")

# HTTP_X_REQUEST_ID, which is the key actually present on request.META.
REQUEST_ID_HEADER = "HTTP_X_REQUEST_ID"

# Mask credentials before constructing either logged URL field.
SENSITIVE_QUERY_PARAMS = frozenset(
    {
        "access_token",
        "api_key",
        "code",
        "code_verifier",
        "id_token",
        "key",
        "password",
        "refresh_token",
        "secret",
        "state",
        "token",
    }
)
REDACTED = "REDACTED"


def redact_query_string(query) -> str:
    """Keep repeated query parameters while masking credential values."""
    items = query.lists() if hasattr(query, "lists") else query.items()
    return urlencode(
        [
            (key, REDACTED if key.lower() in SENSITIVE_QUERY_PARAMS else value)
            for key, value in items
        ],
        doseq=True,
    )


def original_url(request) -> str:
    """Absolute URL with a redacted query; fall back to the path for bad hosts."""
    try:
        url = f"{request.scheme}://{request.get_host()}{request.path}"
    except DisallowedHost:
        url = request.path
    query = redact_query_string(request.GET)
    return f"{url}?{query}" if query else url


def http_version(request) -> str | None:
    return (
        getattr(request, "scope", {}).get("http_version")
        or request.META.get("SERVER_PROTOCOL", "").partition("/")[2]
        or None
    )


def response_bytes(response) -> int | None:
    """Size of the buffered response body, if available."""
    if response.streaming or not getattr(response, "is_rendered", True):
        return None
    return len(response.content)


def _request_id(request):
    """The inbound correlation id, or a fresh one for this request."""
    existing = getattr(request, "request_id", None)
    if existing:
        return existing
    return request.META.get(REQUEST_ID_HEADER) or str(uuid.uuid4())


class RequestIdMiddleware:
    """Bind the request for logging and echo its ID in the response."""

    sync_capable = True
    async_capable = True

    def __init__(self, get_response):
        self.get_response = get_response
        self.async_mode = iscoroutinefunction(get_response)
        if self.async_mode:
            markcoroutinefunction(self)

    def __call__(self, request):
        if self.async_mode:
            return self.__acall__(request)
        request.request_id = _request_id(request)
        with request_context(request):
            response = self.get_response(request)
            response["X-Request-Id"] = request.request_id
            return response

    async def __acall__(self, request):
        request.request_id = _request_id(request)
        with request_context(request):
            response = await self.get_response(request)
            response["X-Request-Id"] = request.request_id
            return response


class CSRFTokenMiddleware(MiddlewareMixin):
    """Hand out the CSRF cookie that cookie-authenticated writes depend on."""

    def process_response(self, request, response):
        # Only for cookie-authenticated API traffic.
        if request.path.startswith("/api/"):
            from django.middleware.csrf import get_token

            get_token(request)
        return response


class RequestResponseLoggingMiddleware(MiddlewareMixin):
    """One ECS access event per API response, including latency in nanoseconds."""

    LOGGED_PREFIX = "/api/"
    SKIPPED_PREFIX = "/api/v1/health/"

    def _is_logged(self, request):
        return request.path.startswith(
            self.LOGGED_PREFIX
        ) and not request.path.startswith(self.SKIPPED_PREFIX)

    def process_request(self, request):
        if self._is_logged(request):
            request.access_log_start_ns = time.perf_counter_ns()

    def process_response(self, request, response):
        if not self._is_logged(request):
            return response

        start = getattr(request, "access_log_start_ns", None)
        failed = response.status_code >= 400

        extra = {
            "http.response.status_code": response.status_code,
            "url.original": original_url(request),
            "url.query": redact_query_string(request.GET),
            "url.scheme": request.scheme,
            "http.version": http_version(request),
            "network.protocol": "http",
            "http.response.body.bytes": response_bytes(response),
            "event.kind": "event",
            "event.category": ["web"],
            "event.type": ["access"],
            "event.outcome": "failure" if failed else "success",
        }
        if start is not None:
            extra["event.duration"] = time.perf_counter_ns() - start

        if response.status_code >= 500:
            logger.error("API Request Failed", extra=extra)
        elif failed:
            logger.warning("API Request Rejected", extra=extra)
        else:
            logger.info("API Request Completed", extra=extra)
        return response


class PerformanceLoggingMiddleware(MiddlewareMixin):
    SLOW_REQUEST_THRESHOLD = 1.0

    def process_request(self, request):
        if request.path.startswith("/api/v1/health/"):
            return None
        request.start_time_ns = time.perf_counter_ns()

    def process_response(self, request, response):
        if request.path.startswith("/api/v1/health/"):
            return response
        if hasattr(request, "start_time_ns"):
            duration = time.perf_counter_ns() - request.start_time_ns

            if duration > self.SLOW_REQUEST_THRESHOLD * 1_000_000_000:
                logger.warning(
                    "Slow Request",
                    extra={
                        "event.duration": duration,
                        "http.response.status_code": response.status_code,
                    },
                )
        return response
