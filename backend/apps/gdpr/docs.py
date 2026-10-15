from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import (
    OpenApiParameter,
    OpenApiResponse,
    extend_schema,
    inline_serializer,
)
from rest_framework import serializers

from apps.gdpr.serializers import ExportRequestSerializer

TAGS = ["GDPR data export"]

UNAUTHORIZED = OpenApiResponse(
    description="Authentication credentials were not provided or are invalid."
)
NOT_FOUND = OpenApiResponse(
    description="No export with this id belonging to the caller."
)
STILL_BUILDING = OpenApiResponse(
    description="The export is still being prepared. Poll the status endpoint.",
)
BUILD_FAILED = OpenApiResponse(
    description="The export could not be generated. Request a new one.",
)
GONE = OpenApiResponse(
    description="The export expired and was deleted, or its file is gone."
)

EXPORT_ID_PARAM = OpenApiParameter(
    name="pk",
    type=OpenApiTypes.UUID,
    location=OpenApiParameter.PATH,
    description="ID of the export request.",
)


export_list_schema = extend_schema(
    methods=["GET"],
    tags=TAGS,
    summary="List the caller's exports",
    responses={
        200: ExportRequestSerializer(many=True),
        401: UNAUTHORIZED,
    },
)

export_request_schema = extend_schema(
    methods=["POST"],
    tags=TAGS,
    summary="Request a personal data export",
    description=(
        "Queues an asynchronous build and returns the pending request. A second "
        "call while one is still building returns the in-flight request instead "
        "of queueing a duplicate."
    ),
    # No request body: POST with an empty body queues the build.
    request=None,
    responses={
        202: ExportRequestSerializer,
        401: UNAUTHORIZED,
    },
)

export_detail_schema = extend_schema(
    tags=TAGS,
    summary="Status of one export",
    description="Scoped to the caller: another user's id returns 404.",
    parameters=[EXPORT_ID_PARAM],
    responses={
        200: ExportRequestSerializer,
        401: UNAUTHORIZED,
        404: NOT_FOUND,
    },
)

export_download_schema = extend_schema(
    tags=TAGS,
    summary="Download the export archive",
    description=(
        "Streams the gzipped JSON archive. Requires the caller's session; the "
        "export id alone is not sufficient."
    ),
    parameters=[EXPORT_ID_PARAM],
    responses={
        200: OpenApiTypes.BINARY,
        202: STILL_BUILDING,
        401: UNAUTHORIZED,
        404: NOT_FOUND,
        409: BUILD_FAILED,
        410: GONE,
    },
)

export_link_schema = extend_schema(
    tags=TAGS,
    summary="Email a presigned download URL",
    description=(
        "Queues a task that emails a short-lived presigned URL to the account "
        "address. The URL itself is never returned in a response. Bearer "
        "capability: whoever holds the URL can read the export until it expires."
    ),
    parameters=[EXPORT_ID_PARAM],
    # No request body: POST with an empty body queues the email.
    request=None,
    responses={
        202: inline_serializer(
            name="ExportLinkQueued",
            fields={
                "detail": serializers.CharField(),
                "expires_in": serializers.IntegerField(),
            },
        ),
        401: UNAUTHORIZED,
        404: NOT_FOUND,
        409: BUILD_FAILED,
        410: GONE,
    },
)

export_revoke_schema = extend_schema(
    methods=["DELETE"],
    tags=TAGS,
    summary="Delete an export early",
    description="Removes the stored object and its row immediately.",
    parameters=[EXPORT_ID_PARAM],
    responses={
        204: None,
        401: UNAUTHORIZED,
        404: NOT_FOUND,
    },
)
