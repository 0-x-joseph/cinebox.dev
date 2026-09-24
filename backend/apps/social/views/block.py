from django.contrib.auth import get_user_model
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.social.docs.block import (
    block_status_schema,
    block_user_schema,
    list_blocked_schema,
    list_blockers_schema,
    unblock_user_schema,
)
from apps.social.exceptions import (
    AlreadyBlockedError,
    CannotBlockSelfError,
    NotBlockedError,
)
from apps.social.serializers import (
    BlockSerializer,
    BlockStatusSerializer,
    BlockedUserSerializer,
    CreateBlockSerializer,
)
from apps.social.services.block import BlockService

User = get_user_model()


@block_user_schema
@api_view(["POST"])
@permission_classes([IsAuthenticated])
def block_user_view(request):
    serializer = CreateBlockSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)

    try:
        target = User.objects.get(pk=serializer.validated_data["user_id"])
    except User.DoesNotExist:
        return Response({"error": "User not found."}, status=status.HTTP_404_NOT_FOUND)

    try:
        block = BlockService.block(
            blocker=request.user,
            blocked=target,
            reason=serializer.validated_data.get("reason", ""),
        )
    except CannotBlockSelfError as e:
        return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)
    except AlreadyBlockedError as e:
        return Response({"error": str(e)}, status=status.HTTP_409_CONFLICT)

    return Response(BlockSerializer(block).data, status=status.HTTP_201_CREATED)


@unblock_user_schema
@api_view(["DELETE"])
@permission_classes([IsAuthenticated])
def unblock_user_view(request, user_id):
    try:
        target = User.objects.get(pk=user_id)
    except User.DoesNotExist:
        return Response({"error": "User not found."}, status=status.HTTP_404_NOT_FOUND)

    try:
        BlockService.unblock(request.user, target)
    except NotBlockedError as e:
        return Response({"error": str(e)}, status=status.HTTP_404_NOT_FOUND)

    return Response(status=status.HTTP_204_NO_CONTENT)


@list_blocked_schema
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def list_blocked_view(request):
    try:
        page = int(request.query_params.get("page", 1))
        page_size = int(request.query_params.get("page_size", 20))
    except ValueError:
        return Response(
            {"error": "page and page_size must be integers."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    data = BlockService.blocked_ids_paginated(request.user, page, page_size)
    return Response(BlockedUserSerializer(data, many=True).data)


@list_blockers_schema
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def list_blockers_view(request):
    qs = BlockService.list_blockers_of(request.user)
    data = [
        {
            "user_id": b.blocker_id,
            "username": b.blocker.username,
            "reason": b.reason,
            "created_at": b.created_at.isoformat(),
        }
        for b in qs
    ]
    return Response(BlockedUserSerializer(data, many=True).data)


@block_status_schema
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def block_status_view(request, user_id):
    try:
        target = User.objects.get(pk=user_id)
    except User.DoesNotExist:
        return Response({"error": "User not found."}, status=status.HTTP_404_NOT_FOUND)

    payload = {
        "user_id": target.id,
        "is_blocked": BlockService.is_blocked(request.user, target),
        "has_blocked": BlockService.has_blocked(request.user, target),
        "is_blocked_by": BlockService.has_blocked(target, request.user),
    }
    return Response(BlockStatusSerializer(payload).data)
