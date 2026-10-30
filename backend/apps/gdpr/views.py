from functools import partial

from django.http import FileResponse
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.activity.services import log_with_req
from apps.gdpr.docs import (
    export_detail_schema,
    export_download_schema,
    export_link_schema,
    export_list_schema,
    export_request_schema,
    export_revoke_schema,
)
from apps.gdpr.serializers import ExportLinkResponseSerializer, ExportRequestSerializer
from apps.gdpr.services.exports import ExportService


@export_list_schema
@export_request_schema
@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def export_collection(request):
    if request.method == "GET":
        exports = ExportService.list_for_user(request.user)
        return Response(ExportRequestSerializer(exports, many=True).data)
    export = ExportService.request_export(
        request.user, activity_logger=partial(log_with_req, request)
    )
    return Response(
        ExportRequestSerializer(export).data, status=status.HTTP_202_ACCEPTED
    )


@export_detail_schema
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def export_detail(request, pk):
    export = ExportService.get_owned(request.user, pk)
    return Response(ExportRequestSerializer(export).data)


@export_download_schema
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def export_download(request, pk):
    export, handle = ExportService.open_download(
        request.user, pk, activity_logger=partial(log_with_req, request)
    )
    filename = f"personal-data-{request.user.pk}-{export.pk}.json.gz"
    response = FileResponse(handle, as_attachment=True, filename=filename)
    response["Cache-Control"] = "no-store"
    return response


@export_link_schema
@api_view(["POST"])
@permission_classes([IsAuthenticated])
def export_link(request, pk):
    ttl = ExportService.request_link(
        request.user, pk, activity_logger=partial(log_with_req, request)
    )
    serializer = ExportLinkResponseSerializer(
        {
            "detail": (
                "The download link is on its way to your email address. "
                "It expires soon after it is sent."
            ),
            "expires_in": ttl,
        }
    )
    return Response(serializer.data, status=status.HTTP_202_ACCEPTED)


@export_revoke_schema
@api_view(["DELETE"])
@permission_classes([IsAuthenticated])
def export_revoke(request, pk):
    ExportService.revoke(
        request.user, pk, activity_logger=partial(log_with_req, request)
    )
    return Response(status=status.HTTP_204_NO_CONTENT)
