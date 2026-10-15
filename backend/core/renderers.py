import uuid
from datetime import datetime, timezone
from http import HTTPStatus

from django.conf import settings
from rest_framework.renderers import JSONRenderer


class StandardJSONRenderer(JSONRenderer):
    """
    Wraps every DRF response in a consistent envelope:

    {
        "success": true,
        "status": 200,
        "message": "OK",
        "data": { ... },      # present on success
        "errors": null,       # present on failure
        "meta": { ... }       # pagination, extra info
    }
    """

    def render(self, data, accepted_media_type=None, renderer_context=None):
        renderer_context = renderer_context or {}
        response = renderer_context.get("response")
        request = renderer_context.get("request")
        status_code = response.status_code if response else 200

        success = 200 <= status_code < 300

        if success:
            payload_data = data
            errors = None
        else:
            payload_data = None
            errors = data

        request_meta = getattr(request, "META", {})
        request_id = next(
            (
                value
                for value in (
                    getattr(request, "request_id", None),
                    request_meta.get("HTTP_X_REQUEST_ID"),
                    request_meta.get("HTTP_X_Request_Id"),
                )
                if isinstance(value, str) and value
            ),
            None,
        )
        if request_id is None:
            request_id = str(uuid.uuid4())

        meta = {
            "api_version": getattr(settings, "API_VERSION", "v1"),
            "request_id": request_id,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        if isinstance(data, dict):
            if "count" in data and "results" in data:
                meta["pagination"] = {
                    "count": data.get("count"),
                    "next": data.get("next"),
                    "previous": data.get("previous"),
                }
                payload_data = data.get("results")

            if "meta" in data:
                meta.update(data.pop("meta"))
        envelope = {
            "success": success,
            "status_code": status_code,
            "message": HTTPStatus(status_code).phrase,
            "data": payload_data,
            "errors": errors,
        }
        if meta:
            envelope["meta"] = meta

        return super().render(envelope, accepted_media_type, renderer_context)
