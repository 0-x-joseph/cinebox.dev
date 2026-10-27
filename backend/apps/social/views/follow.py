from functools import partial

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.activity.services import log_with_req
from apps.social.docs.follow import (
    follower_list_schema,
    followers_count_schema,
    following_count_schema,
    following_list_schema,
    toggle_follow_schema,
)
from apps.social.pagination import FollowPagination
from apps.social.serializers import (
    FollowersCountSerializer,
    FollowingCountSerializer,
    FollowStatusSerializer,
    FollowTargetSerializer,
)
from apps.social.services.follow import FollowService

User = get_user_model()


def _paginated_response(request, follows):
    paginator = FollowPagination()
    page = paginator.paginate_queryset(follows, request)
    return paginator.get_paginated_response(page)


@toggle_follow_schema
@api_view(["POST"])
@permission_classes([IsAuthenticated])
def toggle_follow(request, user_id):
    serializer = FollowTargetSerializer(data={"user_id": user_id})
    serializer.is_valid(raise_exception=True)
    try:
        target = User.objects.get(pk=serializer.validated_data["user_id"])
    except User.DoesNotExist:
        return Response(
            {"error": "UserId does not exist"}, status=status.HTTP_404_NOT_FOUND
        )

    try:
        follow_status = FollowService.toggle_follow(
            request.user, target, activity_logger=partial(log_with_req, request)
        )
    except PermissionDenied as exc:
        return Response({"error": str(exc)}, status=status.HTTP_403_FORBIDDEN)
    except ValidationError as exc:
        return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
    return Response(FollowStatusSerializer({"status": follow_status}).data)


@following_list_schema
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def following_list(request, username):
    try:
        target = User.objects.get(username=username)
    except User.DoesNotExist:
        return Response(
            {"error": "Username does not exist"}, status=status.HTTP_404_NOT_FOUND
        )
    return _paginated_response(request, FollowService.get_following_list(target))


@follower_list_schema
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def follower_list(request, username):
    try:
        target = User.objects.get(username=username)
    except User.DoesNotExist:
        return Response(
            {"error": "Username does not exist"}, status=status.HTTP_404_NOT_FOUND
        )
    return _paginated_response(request, FollowService.get_followers_list(target))


@followers_count_schema
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def followers_count(request, username):
    try:
        target = User.objects.get(username=username)
    except User.DoesNotExist:
        return Response(
            {"error": "Username does not exist"}, status=status.HTTP_404_NOT_FOUND
        )
    return Response(
        FollowersCountSerializer(
            {"followers": FollowService.get_followers_count(target)}
        ).data
    )


@following_count_schema
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def following_count(request, username):
    try:
        target = User.objects.get(username=username)
    except User.DoesNotExist:
        return Response(
            {"error": "Username does not exist"}, status=status.HTTP_404_NOT_FOUND
        )
    return Response(
        FollowingCountSerializer(
            {"following": FollowService.get_following_count(target)}
        ).data
    )
