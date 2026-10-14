from rest_framework import status
from rest_framework.response import Response


def success_response(
    data=None,
    message: str = None,
    meta: dict = None,
    status_code: int = status.HTTP_200_OK,
) -> Response:
    """
    Return a successful response. The renderer wraps this automatically,
    but you can attach a custom message or meta dict from the view layer.

    Usage:
        return success_response(serializer.data, status_code=201)
        return success_response(
            serializer.data, message="Profile updated", meta={"plan": "pro"}
        )
    """

    payload = data if data is not None else {}
    if isinstance(payload, dict) and meta:
        payload["meta"] = meta
    response = Response(payload, status=status_code)
    if message:
        response["X-Message"] = message
    return response


def error_response(
    errors=None, message: str = None, status_code: int = status.HTTP_400_BAD_REQUEST
) -> Response:
    """
    Return an error response.

    Usage:
        return error_response(serializer.errors, status_code=400)
        return error_response({"detail": "Not found."}, status_code=404)
    """
    payload = errors if errors is not None else {}
    response = Response(payload, status_code)
    if message:
        response["X-Message"] = message
    return response
