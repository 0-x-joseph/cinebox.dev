import logging

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import exception_handler

logger = logging.getLogger("trans")


def custom_exception_handler(exc, context):
    """
    Ensures unhandled exceptions are also wrapped by the renderer.
    Register in settings:
        REST_FRAMEWORK = {
            "EXCEPTION_HANDLER": "core.exceptions.custom_exception_handler"
        }
    """
    response = exception_handler(exc, context)

    if response is not None:
        if not isinstance(response.data, dict):
            response.data = {"detail": response.data}
        return response

    # Returning a response prevents Django from logging the exception itself.
    # ecs-logging derives error.type/message/stack_trace from exc_info.
    logger.exception(
        "Unhandled API exception",
        exc_info=(type(exc), exc, exc.__traceback__),
        extra={
            "http.response.status_code": 500,
            "event.kind": "event",
            "event.category": ["web"],
            "event.outcome": "failure",
        },
    )

    return Response(
        {"detail": "An unexpected error occurred. Please try again later."},
        status=status.HTTP_500_INTERNAL_SERVER_ERROR,
    )
