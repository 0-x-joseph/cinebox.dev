from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import (
    AllowAny,
    IsAuthenticated,
    IsAuthenticatedOrReadOnly,
)
from rest_framework.response import Response

from apps.media.models import Media
from apps.watchlists.docs import (
    add_item_schema,
    create_watchlist_schema,
    delete_watchlist_schema,
    move_item_schema,
    my_watchlists_schema,
    public_watchlists_schema,
    remove_item_schema,
    search_in_watchlist_schema,
    search_watchlists_schema,
    set_default_watchlist_schema,
    toggle_watchlist_item_schema,
    trending_watchlists_schema,
    update_item_status_schema,
    update_watchlist_schema,
    user_public_watchlists_schema,
    user_watchlists_schema,
    watchlist_detail_schema,
    watchlist_items_schema,
    watchlist_media_state_schema,
    watchlist_stats_schema,
    watchlists_containing_media_schema,
)
from apps.watchlists.models import Watchlist
from apps.watchlists.pagination import WatchlistPagination
from apps.watchlists.permissions import (
    IsOwnerOrReadOnly,
    IsWatchlistOwner,
    enforce_object_permission,
)
from apps.watchlists.serializers import (
    AddWatchlistItemResponseSerializer,
    AddWatchlistItemSerializer,
    CreateWatchlistSerializer,
    MoveWatchlistItemSerializer,
    PublicWatchlistsQuerySerializer,
    SearchWatchlistsQuerySerializer,
    ToggleWatchlistItemResponseSerializer,
    ToggleWatchlistItemSerializer,
    TrendingWatchlistsQuerySerializer,
    UpdateWatchlistItemStatusSerializer,
    UpdateWatchlistSerializer,
    WatchlistDetailSerializer,
    WatchlistItemSerializer,
    WatchlistItemsQuerySerializer,
    WatchlistMediaStateSerializer,
    WatchlistSerializer,
    WatchlistStatsSerializer,
)
from apps.watchlists.services import WatchlistService

User = get_user_model()


def _paginated_response(request, items, serializer_class):
    paginator = WatchlistPagination()
    page = paginator.paginate_queryset(items, request)
    if page is not None:
        return paginator.get_paginated_response(serializer_class(page, many=True).data)
    return Response(serializer_class(items, many=True).data)


@public_watchlists_schema
@api_view(["GET"])
@permission_classes([AllowAny])
def public_watchlists(request):
    query = PublicWatchlistsQuerySerializer(data=request.query_params)
    query.is_valid(raise_exception=True)
    items = WatchlistService.get_public_watchlists(**query.validated_data)
    return Response(WatchlistSerializer(items, many=True).data)


@trending_watchlists_schema
@api_view(["GET"])
@permission_classes([AllowAny])
def trending_watchlists(request):
    query = TrendingWatchlistsQuerySerializer(data=request.query_params)
    query.is_valid(raise_exception=True)
    items = WatchlistService.get_trending_watchlists(**query.validated_data)
    return Response(WatchlistSerializer(items, many=True).data)


@watchlists_containing_media_schema
@api_view(["GET"])
@permission_classes([AllowAny])
def watchlists_containing_media(request, media_id):
    media = get_object_or_404(Media, id=media_id)
    items = WatchlistService.get_watchlists_containing(media, viewer=request.user)
    return _paginated_response(request, items, WatchlistSerializer)


@user_watchlists_schema
@create_watchlist_schema
@api_view(["GET", "POST"])
@permission_classes([IsAuthenticatedOrReadOnly])
def user_watchlists(request, username):
    owner = get_object_or_404(User, username=username)
    if request.method == "GET":
        items = WatchlistService.get_user_watchlists(owner, viewer=request.user)
        return _paginated_response(request, items, WatchlistSerializer)

    if request.user != owner:
        return Response(
            {"error": "You can only create watchlists on your own account."},
            status=status.HTTP_403_FORBIDDEN,
        )

    serializer = CreateWatchlistSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    try:
        watchlist = WatchlistService.create_watchlist(
            request.user, **serializer.validated_data
        )
    except ValidationError as exc:
        return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
    return Response(WatchlistSerializer(watchlist).data, status=status.HTTP_201_CREATED)


@user_public_watchlists_schema
@api_view(["GET"])
@permission_classes([AllowAny])
def user_public_watchlists(request, username):
    owner = get_object_or_404(User, username=username)
    items = WatchlistService.get_user_public_watchlists(owner, viewer=request.user)
    return _paginated_response(request, items, WatchlistSerializer)


@my_watchlists_schema
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def my_watchlists(request):
    items = WatchlistService.get_user_watchlists(request.user, viewer=request.user)
    return _paginated_response(request, items, WatchlistSerializer)


@watchlist_detail_schema
@update_watchlist_schema
@delete_watchlist_schema
@api_view(["GET", "PATCH", "DELETE"])
@permission_classes([IsAuthenticatedOrReadOnly, IsOwnerOrReadOnly])
def watchlist_detail(request, watchlist_id):
    try:
        watchlist = WatchlistService.get_watchlist_detail(watchlist_id, request.user)
    except PermissionDenied as exc:
        return Response({"error": str(exc)}, status=status.HTTP_403_FORBIDDEN)

    if request.method == "GET":
        return Response(WatchlistDetailSerializer(watchlist).data)

    enforce_object_permission(IsWatchlistOwner, request, watchlist)
    if request.method == "PATCH":
        serializer = UpdateWatchlistSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        try:
            updated = WatchlistService.update_watchlist(
                request.user, watchlist_id, **serializer.validated_data
            )
        except PermissionDenied as exc:
            return Response({"error": str(exc)}, status=status.HTTP_403_FORBIDDEN)
        except ValidationError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(WatchlistSerializer(updated).data)

    try:
        WatchlistService.delete_watchlist(request.user, watchlist_id)
    except PermissionDenied as exc:
        return Response({"error": str(exc)}, status=status.HTTP_403_FORBIDDEN)
    except ValidationError as exc:
        return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
    return Response(status=status.HTTP_204_NO_CONTENT)


@set_default_watchlist_schema
@api_view(["POST"])
@permission_classes([IsAuthenticated])
def set_default_watchlist(request, watchlist_id):
    watchlist = WatchlistService.set_default_watchlist(request.user, watchlist_id)
    return Response(WatchlistSerializer(watchlist).data)


@watchlist_items_schema
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def watchlist_items(request, watchlist_id):
    query = WatchlistItemsQuerySerializer(data=request.query_params)
    query.is_valid(raise_exception=True)
    try:
        items = WatchlistService.get_watchlist_items(
            watchlist_id, request.user, **query.validated_data
        )
    except PermissionDenied as exc:
        return Response({"error": str(exc)}, status=status.HTTP_403_FORBIDDEN)
    return _paginated_response(request, items, WatchlistItemSerializer)


@watchlist_stats_schema
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def watchlist_stats(request, watchlist_id):
    try:
        stats = WatchlistService.get_watchlist_stats(watchlist_id, request.user)
    except PermissionDenied as exc:
        return Response({"error": str(exc)}, status=status.HTTP_403_FORBIDDEN)
    return Response(WatchlistStatsSerializer(stats).data)


@add_item_schema
@api_view(["POST"])
@permission_classes([IsAuthenticated])
def add_item(request, watchlist_id):
    watchlist = get_object_or_404(Watchlist, id=watchlist_id)
    enforce_object_permission(IsWatchlistOwner, request, watchlist)
    serializer = AddWatchlistItemSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    media = get_object_or_404(Media, id=serializer.validated_data["media_id"])
    try:
        item, created = WatchlistService.add_to_watchlist(
            request.user, media, watchlist_id, serializer.validated_data["status"]
        )
    except PermissionDenied as exc:
        return Response({"error": str(exc)}, status=status.HTTP_403_FORBIDDEN)
    except ValidationError as exc:
        return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
    return Response(
        AddWatchlistItemResponseSerializer({"item": item, "created": created}).data,
        status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
    )


@remove_item_schema
@api_view(["DELETE"])
@permission_classes([IsAuthenticated])
def remove_item(request, watchlist_id, media_id):
    watchlist = get_object_or_404(Watchlist, id=watchlist_id)
    enforce_object_permission(IsWatchlistOwner, request, watchlist)
    media = get_object_or_404(Media, id=media_id)
    try:
        removed = WatchlistService.remove_from_watchlist(
            request.user, media, watchlist_id
        )
    except PermissionDenied as exc:
        return Response({"error": str(exc)}, status=status.HTTP_403_FORBIDDEN)
    if not removed:
        return Response({"error": "Item not found"}, status=status.HTTP_404_NOT_FOUND)
    return Response(status=status.HTTP_204_NO_CONTENT)


@update_item_status_schema
@api_view(["PATCH"])
@permission_classes([IsAuthenticated])
def update_item_status(request, watchlist_id, media_id):
    watchlist = get_object_or_404(Watchlist, id=watchlist_id)
    enforce_object_permission(IsWatchlistOwner, request, watchlist)
    serializer = UpdateWatchlistItemStatusSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    media = get_object_or_404(Media, id=media_id)
    try:
        item = WatchlistService.update_item_status(
            request.user, media, serializer.validated_data["status"], watchlist_id
        )
    except ValidationError as exc:
        return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
    return Response(WatchlistItemSerializer(item).data)


@move_item_schema
@api_view(["POST"])
@permission_classes([IsAuthenticated])
def move_item(request, media_id):
    serializer = MoveWatchlistItemSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    for watchlist_id in serializer.validated_data.values():
        get_object_or_404(Watchlist, id=watchlist_id, user=request.user)
    media = get_object_or_404(Media, id=media_id)
    try:
        item = WatchlistService.move_item_to_watchlist(
            request.user, media, **serializer.validated_data
        )
    except ValidationError as exc:
        return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
    return Response(WatchlistItemSerializer(item).data)


@watchlist_media_state_schema
@toggle_watchlist_item_schema
@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def toggle_watchlist_item(request, media_id):
    media = get_object_or_404(Media, id=media_id)
    state = WatchlistService.get_user_watchlist_status_for_media(request.user, media)
    if request.method == "GET":
        return Response(WatchlistMediaStateSerializer(state).data)

    serializer = ToggleWatchlistItemSerializer(
        data={} if state["in_watchlist"] else request.data
    )
    serializer.is_valid(raise_exception=True)
    try:
        result = WatchlistService.toggle_watchlist_item(
            request.user, media, **serializer.validated_data
        )
    except PermissionDenied as exc:
        return Response({"error": str(exc)}, status=status.HTTP_403_FORBIDDEN)
    except ValidationError as exc:
        return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
    return Response(ToggleWatchlistItemResponseSerializer(result).data)


@search_watchlists_schema
@api_view(["GET"])
@permission_classes([AllowAny])
def search_watchlists(request, username):
    query = SearchWatchlistsQuerySerializer(data=request.query_params)
    query.is_valid(raise_exception=True)
    owner = get_object_or_404(User, username=username)
    items = WatchlistService.search_user_watchlists(
        owner, query.validated_data["q"], viewer=request.user
    )
    return _paginated_response(request, items, WatchlistSerializer)


@search_in_watchlist_schema
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def search_in_watchlist(request, watchlist_id):
    query = SearchWatchlistsQuerySerializer(data=request.query_params)
    query.is_valid(raise_exception=True)
    try:
        items = WatchlistService.search_in_watchlist(
            watchlist_id, request.user, query.validated_data["q"]
        )
    except PermissionDenied as exc:
        return Response({"error": str(exc)}, status=status.HTTP_403_FORBIDDEN)
    return _paginated_response(request, items, WatchlistItemSerializer)
