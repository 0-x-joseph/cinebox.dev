from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.activity.choices import EventType
from apps.activity.services import log_with_req
from apps.social.docs.follow import (
    follower_list_schema,
    followers_count_schema,
    following_count_schema,
    following_list_schema,
    toggle_follow_schema,
)
from apps.social.services.follow import (
    follow_user,
    get_followers_count,
    get_followers_list,
    get_following_count,
    get_following_list,
    invalidate_follow_caches,
    is_following,
    unfollow_user,
)
from apps.users.services import invalidate_user_profile

User = get_user_model()


@toggle_follow_schema
@api_view(["POST"])
@permission_classes([IsAuthenticated])
def toggle_follow(request, user_id):
    try:
        target_user = get_object_or_404(User, id=user_id)

        follow_status = ""
        if is_following(request.user, target_user):
            unfollow_user(request.user, target_user)
            follow_status = "unfollowed"
        else:
            follow_user(request.user, target_user)
            follow_status = "followed"

        event_type = (
            EventType.FOLLOWED_USER
            if follow_status == "followed"
            else EventType.UNFOLLOWED_USER
        )
        log_with_req(request, event_type, {"target_user_id": user_id})
        invalidate_user_profile(request.user.username)
        invalidate_user_profile(target_user.username)
        invalidate_follow_caches(request.user, target_user)

        return Response({"status": follow_status}, status.HTTP_200_OK)
    except PermissionDenied as exc:
        return Response({"error": str(exc)}, status=status.HTTP_403_FORBIDDEN)
    except Http404:
        return Response(
            {"error": "UserId does not exist"}, status=status.HTTP_404_NOT_FOUND
        )
    except Exception:
        return Response(
            {"error": "Internal Server Error - Sorry"},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )


@following_list_schema
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def following_list(request, username):
    try:
        target_user = get_object_or_404(User, username=username)
        follows = get_following_list(target_user)

        paginator = PageNumberPagination()
        paginator.page_size = 20
        result_page = paginator.paginate_queryset(follows, request)

        result = follows
        if result_page is not None:
            result = result_page
        return paginator.get_paginated_response(result)
    except Http404:
        return Response(
            {"error": "Username does not exist"}, status=status.HTTP_404_NOT_FOUND
        )
    except Exception:
        return Response(
            {"error": "Could not retrieve following list"},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )


@follower_list_schema
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def follower_list(request, username):
    try:
        target_user = get_object_or_404(User, username=username)
        follows = get_followers_list(target_user)

        paginator = PageNumberPagination()
        paginator.page_size = 20
        result_page = paginator.paginate_queryset(follows, request)

        _result = follows
        if result_page is not None:
            _result = result_page
        return paginator.get_paginated_response(result_page)
    except Http404:
        return Response(
            {"error": "Username does not exist"}, status=status.HTTP_404_NOT_FOUND
        )
    except Exception:
        return Response(
            {"error": "Could not retrieve followers list"},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )


@followers_count_schema
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def followers_count(request, username):
    try:
        target_user = get_object_or_404(User, username=username)
        count = get_followers_count(target_user)

        return Response({"followers": count}, status=status.HTTP_200_OK)
    except Http404:
        return Response(
            {"error": "Username does not exist"}, status=status.HTTP_404_NOT_FOUND
        )
    except Exception:
        return Response(
            {"error": "Could not retrieve followers list"},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )


@following_count_schema
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def following_count(request, username):
    try:
        target_user = get_object_or_404(User, username=username)
        count = get_following_count(target_user)

        return Response({"following": count}, status=status.HTTP_200_OK)
    except Http404:
        return Response(
            {"error": "Username does not exist"}, status=status.HTTP_404_NOT_FOUND
        )
    except Exception:
        return Response(
            {"error": "Could not retrieve followers list"},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )
