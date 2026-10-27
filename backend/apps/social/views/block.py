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
    BlockedUserSerializer,
    BlockedUsersQuerySerializer,
    BlockerUserSerializer,
    BlockSerializer,
    BlockStatusSerializer,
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
    query = BlockedUsersQuerySerializer(data=request.query_params)
    query.is_valid(raise_exception=True)
    data = BlockService.blocked_ids_paginated(request.user, **query.validated_data)
    return Response(BlockedUserSerializer(data, many=True).data)


@list_blockers_schema
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def list_blockers_view(request):
    data = BlockService.get_blockers(request.user)
    return Response(BlockerUserSerializer(data, many=True).data)


@block_status_schema
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def block_status_view(request, user_id):
    try:
        target = User.objects.get(pk=user_id)
    except User.DoesNotExist:
        return Response({"error": "User not found."}, status=status.HTTP_404_NOT_FOUND)

    payload = BlockService.get_status(request.user, target)
    return Response(BlockStatusSerializer(payload).data)
