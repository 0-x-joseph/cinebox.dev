"""Request metadata for ecs_logging.StdlibFormatter.

Formatting and ECS serialization belong to ecs-logging. This module only adds
application request context to Python log records.
"""

import logging
from contextlib import contextmanager
from contextvars import ContextVar
from ipaddress import ip_address

from django.http import HttpRequest
from django.utils.functional import LazyObject, empty


_request = ContextVar("logging_request", default=None)


@contextmanager
def request_context(request):
    token = _request.set(request)
    try:
        yield
    finally:
        _request.reset(token)


def client_ip(request):
    # The reverse proxy must overwrite forwarded headers on inbound traffic.
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "").split(",")[0].strip()
    for address in (forwarded, request.META.get("REMOTE_ADDR")):
        try:
            return str(ip_address(address))
        except ValueError:
            continue
    return None


def request_fields(request):
    fields = {
        "http.request.id": getattr(request, "request_id", None),
        "http.request.method": request.method,
        "url.path": request.path,
        "client.ip": client_ip(request),
        "user_agent.original": request.META.get("HTTP_USER_AGENT"),
    }
    # DRF authenticates after middleware entry and sets the underlying request's
    # user. Read it when logging, rather than snapshotting an anonymous user.
    user = getattr(request, "user", None)
    # Logging must not trigger a session database lookup from an ASGI task.
    if isinstance(user, LazyObject):
        user = None if user._wrapped is empty else user._wrapped
    if user is not None and user.is_authenticated:
        fields["user.id"] = str(user.pk)
    return {key: value for key, value in fields.items() if value is not None}


class RequestContextFilter(logging.Filter):
    def filter(self, record):
        # Django attaches the request to error records, including those emitted
        # after the middleware has returned and the ambient context has ended.
        request = getattr(record, "request", None)
        if not isinstance(request, HttpRequest):
            request = _request.get()
        if request is not None:
            for key, value in request_fields(request).items():
                record.__dict__.setdefault(key, value)

        status_code = getattr(record, "status_code", None)
        if status_code is not None:
            record.__dict__.setdefault("http.response.status_code", status_code)
        return True
