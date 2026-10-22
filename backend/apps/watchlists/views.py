import logging

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import (
    AllowAny,
    IsAuthenticated,
    IsAuthenticatedOrReadOnly,
)
from rest_framework.response import Response

from apps.media.models import Media
from apps.watchlists import services
from apps.watchlists.models import Watchlist, WatchlistItem
from apps.watchlists.permissions import (
    IsOwnerOrReadOnly,
    IsWatchlistOwner,
    enforce_object_permission,
)
from apps.watchlists.serializers import (
    PublicUserWatchlistsPageSerializer,
    WatchlistDetailSerializer,
    WatchlistItemSerializer,
    WatchlistSerializer,
)

User = get_user_model()

logger = logging.getLogger("trans")


class WatchlistPagination(PageNumberPagination):
    page_size = 20
    page_size_query_param = "page_size"
    max_page_size = 100


def _validate_positive_int(value, param_name, default):
    try:
        result = int(value)
        if result < 1:
            raise ValueError
        return result
    except ValueError, TypeError:
        return default


def _validate_visibility(value):
    if value not in dict(Watchlist.Visibility.choices):
        raise ValidationError(
            f"Invalid visibility '{value}'. Must be one of: "
            f"{', '.join(dict(Watchlist.Visibility.choices).keys())}"
        )
    return value


def _validate_status(value):
    if value not in dict(WatchlistItem.Status.choices):
        raise ValidationError(
            f"Invalid status '{value}'. Must be one of: "
            f"{', '.join(dict(WatchlistItem.Status.choices).keys())}"
        )
    return value


@api_view(["GET"])
@permission_classes([AllowAny])
def public_watchlists(request):
    limit = _validate_positive_int(request.query_params.get("limit", 50), "limit", 50)
    data = services.get_public_watchlists(limit=limit)
    return Response(WatchlistSerializer(data, many=True).data)


@api_view(["GET"])
@permission_classes([AllowAny])
def trending_watchlists(request):
    days = _validate_positive_int(request.query_params.get("days", 7), "days", 7)
    limit = _validate_positive_int(request.query_params.get("limit", 20), "limit", 20)
    data = services.get_trending_watchlists(days=days, limit=limit)
    return Response(WatchlistSerializer(data, many=True).data)


@api_view(["GET"])
@permission_classes([AllowAny])
def watchlists_containing_media(request, media_id):
    media = get_object_or_404(Media, id=media_id)
    viewer = request.user if request.user.is_authenticated else None
    data = services.get_watchlists_containing(media, viewer=viewer)
    paginator = WatchlistPagination()
    page = paginator.paginate_queryset(data, request)
    if page is not None:
        return paginator.get_paginated_response(
            WatchlistSerializer(page, many=True).data
        )
    return Response(WatchlistSerializer(data, many=True).data)


@api_view(["GET", "POST"])
@permission_classes([IsAuthenticatedOrReadOnly])
def user_watchlists(request, username):
    owner = get_object_or_404(User, username=username)

    if request.method == "GET":
        viewer = request.user if request.user.is_authenticated else None
        data = services.get_user_watchlists(owner, viewer=viewer)
        paginator = WatchlistPagination()
        page = paginator.paginate_queryset(data, request)
        if page is not None:
            return paginator.get_paginated_response(
                WatchlistSerializer(page, many=True).data
            )
        return Response(WatchlistSerializer(data, many=True).data)

    if request.user != owner:
        logger.warning(
            "Watchlist create attempted on another account",
            extra={
                "user.id": str(request.user.id),
                "watchlist.owner_id": str(owner.id),
            },
        )
        return Response(
            {"error": "You can only create watchlists on your own account."},
            status=status.HTTP_403_FORBIDDEN,
        )

    name = request.data.get("name")
    if not name:
        return Response(
            {"error": "name is required"}, status=status.HTTP_400_BAD_REQUEST
        )

    visibility = request.data.get("visibility", "private")
    try:
        _validate_visibility(visibility)
    except ValidationError as e:
        return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)

    try:
        watchlist = services.create_watchlist(
            user=request.user,
            name=name,
            description=request.data.get("description", ""),
            visibility=visibility,
        )
    except ValidationError as e:
        return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)
    except Exception:
        logger.error(
            "Error creating watchlist",
            exc_info=True,
            extra={"user.id": str(request.user.id)},
        )
        return Response(
            {"error": "An error occurred while creating the watchlist"},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )

    return Response(WatchlistSerializer(watchlist).data, status=status.HTTP_201_CREATED)


@extend_schema(
    tags=["Watchlists"],
    summary="List a user's public watchlists with title counts",
    description=(
        "Only visibility=public lists are returned, even for owners and followers. "
        "item_count is the number of titles in each list. Newest lists come first. "
        "Public profiles allow anonymous reads; private profiles are owner-only. "
        "Blocks in either direction deny access."
    ),
    parameters=[
        OpenApiParameter("username", str, OpenApiParameter.PATH),
        OpenApiParameter("page", int, default=1),
        OpenApiParameter("page_size", int, default=20, description="Maximum 100."),
    ],
    responses={
        200: PublicUserWatchlistsPageSerializer,
        403: OpenApiResponse(description="Private profile or blocked relationship."),
        404: OpenApiResponse(description="User or page not found."),
    },
)
@api_view(["GET"])
@permission_classes([AllowAny])
def user_public_watchlists(request, username):
    owner = get_object_or_404(User, username=username)
    data = services.get_user_public_watchlists(owner, viewer=request.user)
    paginator = WatchlistPagination()
    page = paginator.paginate_queryset(data, request)
    return paginator.get_paginated_response(WatchlistSerializer(page, many=True).data)


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def my_watchlists(request):
    data = services.get_user_watchlists(request.user, viewer=request.user)
    paginator = WatchlistPagination()
    page = paginator.paginate_queryset(data, request)
    if page is not None:
        return paginator.get_paginated_response(
            WatchlistSerializer(page, many=True).data
        )
    return Response(WatchlistSerializer(data, many=True).data)


@api_view(["GET", "PATCH", "DELETE"])
@permission_classes([IsAuthenticatedOrReadOnly, IsOwnerOrReadOnly])
def watchlist_detail(request, watchlist_id):
    viewer = request.user if request.user.is_authenticated else None

    try:
        watchlist = services.get_watchlist_detail(watchlist_id, viewer)
    except PermissionDenied as e:
        logger.warning(
            "Access denied to watchlist",
            extra={
                "watchlist.id": str(watchlist_id),
                "user.id": str(viewer.id) if viewer else None,
            },
        )
        return Response({"error": str(e)}, status=status.HTTP_403_FORBIDDEN)

    if request.method in ["PATCH", "DELETE"]:
        enforce_object_permission(IsWatchlistOwner, request, watchlist)

    if request.method == "GET":
        return Response(WatchlistDetailSerializer(watchlist).data)

    if request.method == "PATCH":
        try:
            updated = services.update_watchlist(
                user=request.user,
                watchlist_id=watchlist_id,
                name=request.data.get("name"),
                description=request.data.get("description"),
                visibility=request.data.get("visibility"),
            )
        except PermissionDenied as e:
            return Response({"error": str(e)}, status=status.HTTP_403_FORBIDDEN)
        except ValidationError as e:
            return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        except Exception:
            logger.error(
                "Error updating watchlist",
                exc_info=True,
                extra={
                    "user.id": str(request.user.id),
                    "watchlist.id": str(watchlist_id),
                },
            )
            return Response(
                {"error": "An error occurred while updating the watchlist"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )
        return Response(WatchlistSerializer(updated).data)

    try:
        services.delete_watchlist(request.user, watchlist_id)
    except PermissionDenied as e:
        return Response({"error": str(e)}, status=status.HTTP_403_FORBIDDEN)
    except ValidationError as e:
        return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)
    except Exception:
        logger.error(
            "Error deleting watchlist",
            exc_info=True,
            extra={"user.id": str(request.user.id), "watchlist.id": str(watchlist_id)},
        )
        return Response(
            {"error": "An error occurred while deleting the watchlist"},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )
    return Response(status=status.HTTP_204_NO_CONTENT)


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def set_default_watchlist(request, watchlist_id):
    watchlist = get_object_or_404(Watchlist, id=watchlist_id, user=request.user)
    enforce_object_permission(IsWatchlistOwner, request, watchlist)

    try:
        updated = services.set_default_watchlist(request.user, watchlist_id)
    except Exception as e:
        logger.error(
            "Error setting default watchlist",
            exc_info=True,
            extra={"user.id": str(request.user.id), "watchlist.id": str(watchlist_id)},
        )
        return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)
    return Response(WatchlistSerializer(updated).data)


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def watchlist_items(request, watchlist_id):
    viewer = request.user if request.user.is_authenticated else None
    status_filter = request.query_params.get("status")
    if status_filter:
        try:
            _validate_status(status_filter)
        except ValidationError as e:
            return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)
    try:
        items = services.get_watchlist_items(watchlist_id, viewer, status=status_filter)
    except PermissionDenied as e:
        return Response({"error": str(e)}, status=status.HTTP_403_FORBIDDEN)
    page = WatchlistPagination()
    paginated = page.paginate_queryset(items, request)
    if paginated is not None:
        return page.get_paginated_response(
            WatchlistItemSerializer(paginated, many=True).data
        )
    return Response(WatchlistItemSerializer(items, many=True).data)


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def watchlist_stats(request, watchlist_id):
    viewer = request.user if request.user.is_authenticated else None
    try:
        stats = services.get_watchlist_stats(watchlist_id, viewer)
    except PermissionDenied as e:
        return Response({"error": str(e)}, status=status.HTTP_403_FORBIDDEN)
    return Response(stats)


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def add_item(request, watchlist_id):
    watchlist = get_object_or_404(Watchlist, id=watchlist_id)
    enforce_object_permission(IsWatchlistOwner, request, watchlist)

    media_id = request.data.get("media_id")
    if not media_id:
        return Response(
            {"error": "media_id is required"}, status=status.HTTP_400_BAD_REQUEST
        )

    media = get_object_or_404(Media, id=media_id)

    item_status = request.data.get("status", "plan_to_watch")
    try:
        _validate_status(item_status)
    except ValidationError as e:
        return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)

    try:
        item, created = services.add_to_watchlist(
            user=request.user,
            media=media,
            watchlist_id=watchlist_id,
            status=item_status,
        )
    except PermissionDenied as e:
        return Response({"error": str(e)}, status=status.HTTP_403_FORBIDDEN)
    except ValidationError as e:
        return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)
    except Exception as e:
        logger.error(
            "Error adding item to watchlist",
            exc_info=True,
            extra={
                "user.id": str(request.user.id),
                "watchlist.id": str(watchlist_id),
                "movie.id": str(media_id),
            },
        )
        return Response(
            {"error": f"An error occurred while adding the item - {str(e)}"},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )

    return Response(
        {"item": WatchlistItemSerializer(item).data, "created": created},
        status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
    )


@api_view(["DELETE"])
@permission_classes([IsAuthenticated])
def remove_item(request, watchlist_id, media_id):
    watchlist = get_object_or_404(Watchlist, id=watchlist_id)
    enforce_object_permission(IsWatchlistOwner, request, watchlist)

    media = get_object_or_404(Media, id=media_id)
    try:
        removed = services.remove_from_watchlist(
            user=request.user, media=media, watchlist_id=watchlist_id
        )
    except PermissionDenied as e:
        return Response({"error": str(e)}, status=status.HTTP_403_FORBIDDEN)
    except Exception:
        logger.error(
            "Error removing item from watchlist",
            exc_info=True,
            extra={
                "user.id": str(request.user.id),
                "watchlist.id": str(watchlist_id),
                "movie.id": str(media_id),
            },
        )
        return Response(
            {"error": "An error occurred while removing the item"},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )

    if not removed:
        return Response({"error": "Item not found"}, status=status.HTTP_404_NOT_FOUND)
    return Response(status=status.HTTP_204_NO_CONTENT)


@api_view(["PATCH"])
@permission_classes([IsAuthenticated])
def update_item_status(request, watchlist_id, media_id):
    watchlist = get_object_or_404(Watchlist, id=watchlist_id)
    enforce_object_permission(IsWatchlistOwner, request, watchlist)

    new_status = request.data.get("status")
    if not new_status:
        return Response(
            {"error": "status is required"}, status=status.HTTP_400_BAD_REQUEST
        )
    try:
        _validate_status(new_status)
    except ValidationError as e:
        return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)

    media = get_object_or_404(Media, id=media_id)
    try:
        item = services.update_item_status(
            user=request.user, media=media, status=new_status, watchlist_id=watchlist_id
        )
    except ValidationError as e:
        return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)
    except Exception:
        logger.error(
            "Error updating watchlist item status",
            exc_info=True,
            extra={
                "user.id": str(request.user.id),
                "watchlist.id": str(watchlist_id),
                "movie.id": str(media_id),
            },
        )
        return Response(
            {"error": "An error occurred while updating the status"},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )

    return Response(WatchlistItemSerializer(item).data)


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def move_item(request, media_id):
    from_id = request.data.get("from_watchlist_id")
    to_id = request.data.get("to_watchlist_id")
    if not from_id or not to_id:
        return Response(
            {"error": "from_watchlist_id and to_watchlist_id are required"},
            status=status.HTTP_400_BAD_REQUEST,
        )

    from_wl = get_object_or_404(Watchlist, id=from_id, user=request.user)
    to_wl = get_object_or_404(Watchlist, id=to_id, user=request.user)
    enforce_object_permission(IsWatchlistOwner, request, from_wl)
    enforce_object_permission(IsWatchlistOwner, request, to_wl)

    media = get_object_or_404(Media, id=media_id)
    try:
        item = services.move_item_to_watchlist(
            user=request.user,
            media=media,
            from_watchlist_id=from_id,
            to_watchlist_id=to_id,
        )
    except ValidationError as e:
        return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)
    except Exception:
        logger.error(
            "Error moving item between watchlists",
            exc_info=True,
            extra={
                "user.id": str(request.user.id),
                "movie.id": str(media_id),
                "watchlist.id": str(from_id),
                "watchlist.destination_id": str(to_id),
            },
        )
        return Response(
            {"error": "An error occurred while moving the item"},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )

    return Response(WatchlistItemSerializer(item).data)


@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def toggle_watchlist_item(request, media_id):
    media = get_object_or_404(Media, id=media_id)

    if request.method == "GET":
        state = services.get_user_watchlist_status_for_media(request.user, media)
        return Response(state)

    # POST toggle
    is_in = services.is_media_in_user_watchlist(request.user, media)
    if is_in:
        services.remove_from_watchlist(request.user, media)
        return Response({"in_watchlist": False})

    watchlist_id = request.data.get("watchlist_id")
    item_status = request.data.get("status", "plan_to_watch")
    try:
        _validate_status(item_status)
    except ValidationError as e:
        return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)

    try:
        item, _ = services.add_to_watchlist(
            user=request.user,
            media=media,
            watchlist_id=watchlist_id,
            status=item_status,
        )
    except PermissionDenied as e:
        return Response({"error": str(e)}, status=status.HTTP_403_FORBIDDEN)
    except ValidationError as e:
        return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)
    return Response({"in_watchlist": True, "item_id": item.id})


@api_view(["GET"])
@permission_classes([AllowAny])
def search_watchlists(request, username):
    query = request.query_params.get("q", "").strip()
    if not query:
        return Response(
            {"error": "q parameter is required"}, status=status.HTTP_400_BAD_REQUEST
        )

    owner = get_object_or_404(User, username=username)
    viewer = request.user if request.user.is_authenticated else None
    results = services.search_user_watchlists(owner, query, viewer=viewer)
    page = WatchlistPagination()
    paginated = page.paginate_queryset(results, request)
    if paginated is not None:
        return page.get_paginated_response(
            WatchlistSerializer(paginated, many=True).data
        )
    return Response(WatchlistSerializer(results, many=True).data)


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def search_in_watchlist(request, watchlist_id):
    query = request.query_params.get("q", "").strip()
    if not query:
        return Response(
            {"error": "q parameter is required"}, status=status.HTTP_400_BAD_REQUEST
        )

    viewer = request.user if request.user.is_authenticated else None
    try:
        items = services.search_in_watchlist(watchlist_id, viewer, query)
    except PermissionDenied as e:
        return Response({"error": str(e)}, status=status.HTTP_403_FORBIDDEN)
    page = WatchlistPagination()
    paginated = page.paginate_queryset(items, request)
    if paginated is not None:
        return page.get_paginated_response(
            WatchlistItemSerializer(paginated, many=True).data
        )
    return Response(WatchlistItemSerializer(items, many=True).data)
