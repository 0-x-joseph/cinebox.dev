"""Request, inspect, and download a GDPR data export."""

import logging

from django.conf import settings
from django.http import FileResponse
from django.utils import timezone
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.gdpr.docs import (
    export_detail_schema,
    export_download_schema,
    export_link_schema,
    export_list_schema,
    export_request_schema,
    export_revoke_schema,
)
from apps.activity.choices import EventType
from apps.activity.services import log_with_req
from apps.gdpr.models import ExportRequest
from apps.gdpr.serializers import ExportRequestSerializer
from apps.gdpr.services.exporter import delete_export_object
from apps.gdpr.tasks import build_export, send_export_link_email
from core.storage import get_gdpr_exports_storage

logger = logging.getLogger(__name__)


def _presign_ttl() -> int:
    """Seconds a presigned export URL stays valid."""
    return getattr(settings, "GDPR_PRESIGNED_URL_TTL", 3600)


def _expired_response():
    return Response(
        {"detail": "This export has expired. Request a new one."},
        status=status.HTTP_410_GONE,
    )


def _not_ready_response(export_request):
    if export_request.status == ExportRequest.Status.FAILED:
        return Response(
            {"detail": "The export could not be generated. Please try again."},
            status=status.HTTP_409_CONFLICT,
        )
    return Response(
        {"detail": "The export is still being prepared."},
        status=status.HTTP_202_ACCEPTED,
    )


@export_list_schema
@export_request_schema
@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def export_collection(request):
    """List the caller's exports, or request a new one."""
    if request.method == "GET":
        exports = ExportRequest.objects.filter(user=request.user)
        return Response(
            ExportRequestSerializer(exports, many=True).data,
            status=status.HTTP_200_OK,
        )

    pending = ExportRequest.objects.filter(
        user=request.user, status=ExportRequest.Status.PENDING
    ).first()
    if pending is not None:
        return Response(
            ExportRequestSerializer(pending).data, status=status.HTTP_202_ACCEPTED
        )

    export_request = ExportRequest.objects.create(
        user=request.user,
        expires_at=timezone.now()
        + timezone.timedelta(hours=settings.GDPR_EXPORT_TTL_HOURS),
    )
    build_export.delay(str(export_request.pk))
    logger.info(
        "GDPR export requested",
        extra={"export.id": str(export_request.pk), "user.id": str(request.user.pk)},
    )
    log_with_req(
        request,
        EventType.EXPORT_REQUESTED,
        {"export.id": str(export_request.pk)},
    )
    return Response(
        ExportRequestSerializer(export_request).data, status=status.HTTP_202_ACCEPTED
    )


@export_detail_schema
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def export_detail(request, pk):
    """Status of one export. Scoped to the caller, so others' ids 404."""
    export_request = ExportRequest.objects.filter(user=request.user, pk=pk).first()
    if export_request is None:
        return Response({"detail": "Not found."}, status=status.HTTP_404_NOT_FOUND)
    return Response(
        ExportRequestSerializer(export_request).data, status=status.HTTP_200_OK
    )


@export_download_schema
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def export_download(request, pk):
    """Stream the export. Requires the caller's session (see module docstring)."""
    export_request = ExportRequest.objects.filter(user=request.user, pk=pk).first()
    if export_request is None:
        return Response({"detail": "Not found."}, status=status.HTTP_404_NOT_FOUND)
    if export_request.status != ExportRequest.Status.READY:
        return _not_ready_response(export_request)
    if export_request.is_expired:
        return _expired_response()

    storage = get_gdpr_exports_storage()
    try:
        handle = storage.open(export_request.storage_key, "rb")
    except (FileNotFoundError, OSError):
        # Row says ready but the object is gone (manual cleanup, restore).
        return Response(
            {"detail": "The export file is no longer available."},
            status=status.HTTP_410_GONE,
        )

    filename = f"personal-data-{request.user.pk}-{export_request.pk}.json.gz"
    response = FileResponse(handle, as_attachment=True, filename=filename)
    response["Cache-Control"] = "no-store"
    log_with_req(
        request,
        EventType.EXPORT_DOWNLOADED,
        {"export.id": str(export_request.pk)},
    )
    return response


@export_link_schema
@api_view(["POST"])
@permission_classes([IsAuthenticated])
def export_link(request, pk):
    export_request = ExportRequest.objects.filter(user=request.user, pk=pk).first()
    if export_request is None:
        return Response({"detail": "Not found."}, status=status.HTTP_404_NOT_FOUND)
    if export_request.status != ExportRequest.Status.READY:
        return _not_ready_response(export_request)
    if export_request.is_expired:
        return _expired_response()
    if not request.user.email:
        return Response(
            {"detail": "Your account has no email address to send the link to."},
            status=status.HTTP_409_CONFLICT,
        )

    ttl = _presign_ttl()
    send_export_link_email.delay(str(export_request.pk), ttl)
    logger.info(
        "GDPR export link email queued",
        extra={
            "export.id": str(export_request.pk),
            "user.id": str(request.user.pk),
            "export.presigned_ttl": ttl,
        },
    )
    log_with_req(
        request,
        EventType.EXPORT_LINK_REQUESTED,
        {"export.id": str(export_request.pk)},
    )
    return Response(
        {
            "detail": (
                "The download link is on its way to your email address. "
                "It expires soon after it is sent."
            ),
            "expires_in": ttl,
        },
        status=status.HTTP_202_ACCEPTED,
    )


@export_revoke_schema
@api_view(["DELETE"])
@permission_classes([IsAuthenticated])
def export_revoke(request, pk):
    """Delete an export early."""
    export_request = ExportRequest.objects.filter(user=request.user, pk=pk).first()
    if export_request is None:
        return Response({"detail": "Not found."}, status=status.HTTP_404_NOT_FOUND)
    delete_export_object(export_request.storage_key)
    export_request.delete()
    log_with_req(
        request,
        EventType.EXPORT_REVOKED,
        {"export.id": str(pk)},
    )
    return Response(status=status.HTTP_204_NO_CONTENT)
