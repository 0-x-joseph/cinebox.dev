from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema

from apps.watchlists.serializers import (
    AddWatchlistItemResponseSerializer,
    AddWatchlistItemSerializer,
    CreateWatchlistSerializer,
    MoveWatchlistItemSerializer,
    PublicUserWatchlistsPageSerializer,
    PublicWatchlistsQuerySerializer,
    SearchWatchlistsQuerySerializer,
    ToggleWatchlistItemResponseSerializer,
    ToggleWatchlistItemSerializer,
    TrendingWatchlistsQuerySerializer,
    UpdateWatchlistItemStatusSerializer,
    UpdateWatchlistSerializer,
    WatchlistDetailSerializer,
    WatchlistItemSerializer,
    WatchlistItemsPageSerializer,
    WatchlistItemsQuerySerializer,
    WatchlistMediaStateSerializer,
    WatchlistSerializer,
    WatchlistStatsSerializer,
)

TAGS = ["Watchlists"]
UNAUTHORIZED = OpenApiResponse(description="Authentication required.")
FORBIDDEN = OpenApiResponse(description="Watchlist or profile access denied.")
NOT_FOUND = OpenApiResponse(
    description="User, watchlist, media, item, or page not found."
)
VALIDATION_ERROR = OpenApiResponse(description="Invalid request data.")

WATCHLIST_ID = OpenApiParameter("watchlist_id", int, OpenApiParameter.PATH)
MEDIA_ID = OpenApiParameter("media_id", str, OpenApiParameter.PATH)
USERNAME = OpenApiParameter("username", str, OpenApiParameter.PATH)
PAGE = OpenApiParameter(
    "page", str, default="1", description="Page number, or 'last' for the final page."
)
PAGE_SIZE = OpenApiParameter("page_size", int, default=20, description="Maximum 100.")
PAGINATION = [PAGE, PAGE_SIZE]

public_watchlists_schema = extend_schema(
    tags=TAGS,
    summary="List public watchlists",
    description="Recently updated first. Invalid or non-positive limit defaults to 50.",
    parameters=[PublicWatchlistsQuerySerializer],
    responses={200: WatchlistSerializer(many=True)},
)

trending_watchlists_schema = extend_schema(
    tags=TAGS,
    summary="List trending public watchlists",
    description=(
        "Ranked by additions during the requested number of days. "
        "Invalid or non-positive days and limit fall back to 7 and 20."
    ),
    parameters=[TrendingWatchlistsQuerySerializer],
    responses={200: WatchlistSerializer(many=True)},
)

watchlists_containing_media_schema = extend_schema(
    tags=TAGS,
    summary="List visible watchlists containing a media item",
    description=(
        "Paginates up to 20 matching lists. Anonymous readers see public lists."
    ),
    parameters=[MEDIA_ID, *PAGINATION],
    responses={200: PublicUserWatchlistsPageSerializer, 404: NOT_FOUND},
)

user_watchlists_schema = extend_schema(
    methods=["GET"],
    tags=TAGS,
    summary="List a user's visible watchlists",
    description="Default list first. Visibility is evaluated for the current viewer.",
    parameters=[USERNAME, *PAGINATION],
    responses={200: PublicUserWatchlistsPageSerializer, 404: NOT_FOUND},
)

create_watchlist_schema = extend_schema(
    methods=["POST"],
    tags=TAGS,
    summary="Create a watchlist on the authenticated user's account",
    parameters=[USERNAME],
    request=CreateWatchlistSerializer,
    responses={
        201: WatchlistSerializer,
        400: VALIDATION_ERROR,
        401: UNAUTHORIZED,
        403: FORBIDDEN,
        404: NOT_FOUND,
    },
)

user_public_watchlists_schema = extend_schema(
    tags=TAGS,
    summary="List a user's public watchlists with title counts",
    description=(
        "Only visibility=public lists are returned, even for owners and followers. "
        "item_count is the number of titles in each list. Newest lists come first. "
        "Public profiles allow anonymous reads; private profiles are owner-only. "
        "Blocks in either direction deny access."
    ),
    parameters=[USERNAME, *PAGINATION],
    responses={
        200: PublicUserWatchlistsPageSerializer,
        403: FORBIDDEN,
        404: NOT_FOUND,
    },
)

my_watchlists_schema = extend_schema(
    tags=TAGS,
    summary="List my watchlists",
    parameters=PAGINATION,
    responses={
        200: PublicUserWatchlistsPageSerializer,
        401: UNAUTHORIZED,
        404: NOT_FOUND,
    },
)

watchlist_detail_schema = extend_schema(
    methods=["GET"],
    tags=TAGS,
    summary="Get a visible watchlist and its items",
    parameters=[WATCHLIST_ID],
    responses={200: WatchlistDetailSerializer, 403: FORBIDDEN, 404: NOT_FOUND},
)

update_watchlist_schema = extend_schema(
    methods=["PATCH"],
    tags=TAGS,
    summary="Update my watchlist",
    description="Omitted and null fields are left unchanged.",
    parameters=[WATCHLIST_ID],
    request=UpdateWatchlistSerializer,
    responses={
        200: WatchlistSerializer,
        400: VALIDATION_ERROR,
        401: UNAUTHORIZED,
        403: FORBIDDEN,
        404: NOT_FOUND,
    },
)

delete_watchlist_schema = extend_schema(
    methods=["DELETE"],
    tags=TAGS,
    summary="Delete my non-default watchlist",
    parameters=[WATCHLIST_ID],
    request=None,
    responses={
        204: OpenApiResponse(description="Watchlist deleted."),
        400: VALIDATION_ERROR,
        401: UNAUTHORIZED,
        403: FORBIDDEN,
        404: NOT_FOUND,
    },
)

set_default_watchlist_schema = extend_schema(
    tags=TAGS,
    summary="Set my default watchlist",
    parameters=[WATCHLIST_ID],
    request=None,
    responses={200: WatchlistSerializer, 401: UNAUTHORIZED, 404: NOT_FOUND},
)

watchlist_items_schema = extend_schema(
    tags=TAGS,
    summary="List a visible watchlist's items",
    parameters=[WATCHLIST_ID, WatchlistItemsQuerySerializer, *PAGINATION],
    responses={
        200: WatchlistItemsPageSerializer,
        400: VALIDATION_ERROR,
        401: UNAUTHORIZED,
        403: FORBIDDEN,
        404: NOT_FOUND,
    },
)

watchlist_stats_schema = extend_schema(
    tags=TAGS,
    summary="Get a visible watchlist's status counts",
    parameters=[WATCHLIST_ID],
    responses={
        200: WatchlistStatsSerializer,
        401: UNAUTHORIZED,
        403: FORBIDDEN,
        404: NOT_FOUND,
    },
)

add_item_schema = extend_schema(
    tags=TAGS,
    summary="Add a media item to my watchlist",
    description="An existing item is returned unchanged, without another add event.",
    parameters=[WATCHLIST_ID],
    request=AddWatchlistItemSerializer,
    responses={
        200: AddWatchlistItemResponseSerializer,
        201: AddWatchlistItemResponseSerializer,
        400: VALIDATION_ERROR,
        401: UNAUTHORIZED,
        403: FORBIDDEN,
        404: NOT_FOUND,
    },
)

remove_item_schema = extend_schema(
    tags=TAGS,
    summary="Remove a media item from my watchlist",
    parameters=[WATCHLIST_ID, MEDIA_ID],
    request=None,
    responses={
        204: OpenApiResponse(description="Item removed."),
        401: UNAUTHORIZED,
        403: FORBIDDEN,
        404: NOT_FOUND,
    },
)

update_item_status_schema = extend_schema(
    tags=TAGS,
    summary="Update an item's watch status",
    parameters=[WATCHLIST_ID, MEDIA_ID],
    request=UpdateWatchlistItemStatusSerializer,
    responses={
        200: WatchlistItemSerializer,
        400: VALIDATION_ERROR,
        401: UNAUTHORIZED,
        403: FORBIDDEN,
        404: NOT_FOUND,
    },
)

move_item_schema = extend_schema(
    tags=TAGS,
    summary="Move an item between my watchlists",
    parameters=[MEDIA_ID],
    request=MoveWatchlistItemSerializer,
    responses={
        200: WatchlistItemSerializer,
        400: VALIDATION_ERROR,
        401: UNAUTHORIZED,
        404: NOT_FOUND,
    },
)

watchlist_media_state_schema = extend_schema(
    methods=["GET"],
    tags=TAGS,
    summary="Get my watchlist state for a media item",
    parameters=[MEDIA_ID],
    responses={
        200: WatchlistMediaStateSerializer,
        401: UNAUTHORIZED,
        404: NOT_FOUND,
    },
)

toggle_watchlist_item_schema = extend_schema(
    methods=["POST"],
    tags=TAGS,
    summary="Toggle a media item in my watchlists",
    description=(
        "If present, removes the item from all my lists and ignores add-only fields. "
        "Otherwise adds to watchlist_id, or my default list when it is omitted."
    ),
    parameters=[MEDIA_ID],
    request=ToggleWatchlistItemSerializer,
    responses={
        200: ToggleWatchlistItemResponseSerializer,
        400: VALIDATION_ERROR,
        401: UNAUTHORIZED,
        403: FORBIDDEN,
        404: NOT_FOUND,
    },
)

search_watchlists_schema = extend_schema(
    tags=TAGS,
    summary="Search a user's visible watchlists",
    parameters=[USERNAME, SearchWatchlistsQuerySerializer, *PAGINATION],
    responses={
        200: PublicUserWatchlistsPageSerializer,
        400: VALIDATION_ERROR,
        404: NOT_FOUND,
    },
)

search_in_watchlist_schema = extend_schema(
    tags=TAGS,
    summary="Search titles in a visible watchlist",
    parameters=[WATCHLIST_ID, SearchWatchlistsQuerySerializer, *PAGINATION],
    responses={
        200: WatchlistItemsPageSerializer,
        400: VALIDATION_ERROR,
        401: UNAUTHORIZED,
        403: FORBIDDEN,
        404: NOT_FOUND,
    },
)
