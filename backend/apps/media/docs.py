from drf_spectacular.utils import (
    OpenApiExample,
    OpenApiParameter,
    OpenApiResponse,
    extend_schema,
)

from apps.media.serializers import (
    GenresResponseSerializer,
    MediaDetailQuerySerializer,
    MediaDetailSerializer,
    MediaSearchResponseSerializer,
    TrendingQuerySerializer,
    TrendingResponseSerializer,
)

TAGS = ["Media"]
VALIDATION_ERROR = OpenApiResponse(description="Invalid input or TMDB media data.")
UNAVAILABLE = OpenApiResponse(description="TMDB API is temporarily unavailable.")
SERVER_ERROR = OpenApiResponse(description="An unexpected error occurred.")
COMMON_ERRORS = {400: VALIDATION_ERROR, 503: UNAVAILABLE, 500: SERVER_ERROR}

MOVIE_ID = OpenApiParameter(
    "tmdb_id",
    int,
    OpenApiParameter.PATH,
    description="TMDB ID of the movie.",
    examples=[OpenApiExample("Fight Club", value=550)],
)
TV_ID = OpenApiParameter(
    "tmdb_id",
    int,
    OpenApiParameter.PATH,
    description="TMDB ID of the TV show.",
    examples=[OpenApiExample("Breaking Bad", value=1396)],
)
SEARCH_QUERY = OpenApiParameter(
    "query", str, OpenApiParameter.PATH, description="Non-blank search text."
)
PAGE = OpenApiParameter("page", int, description="Page number forwarded to TMDB.")
LANGUAGE = OpenApiParameter(
    "language", str, description="Language preference forwarded to TMDB."
)
INCLUDE_ADULT = OpenApiParameter(
    "include_adult", bool, description="Adult-content filter forwarded to TMDB."
)
UPSTREAM_QUERY = [PAGE, LANGUAGE, INCLUDE_ADULT]

movie_detail_schema = extend_schema(
    tags=TAGS,
    summary="Get movie details",
    description=(
        "Returns local catalogue data enriched with cached TMDB details. "
        "Only view=true records a movie-view activity, including on cache hits. "
        "Other values and omitted parameters do not record a view. "
        "Stored media may return extras_available=false when enrichment fails."
    ),
    parameters=[MOVIE_ID, MediaDetailQuerySerializer],
    responses={
        200: MediaDetailSerializer,
        404: OpenApiResponse(description="Movie not found on TMDB or locally."),
        **COMMON_ERRORS,
    },
)

tv_detail_schema = extend_schema(
    tags=TAGS,
    summary="Get TV show details",
    description=(
        "Returns local catalogue data enriched with cached TMDB details. "
        "Only view=true records a TV-view activity, including on cache hits. "
        "Other values and omitted parameters do not record a view. "
        "Stored media may return extras_available=false when enrichment fails."
    ),
    parameters=[TV_ID, MediaDetailQuerySerializer],
    responses={
        200: MediaDetailSerializer,
        404: OpenApiResponse(description="TV show not found on TMDB or locally."),
        **COMMON_ERRORS,
    },
)

search_movie_schema = extend_schema(
    tags=TAGS,
    summary="Search movies",
    description=(
        "Searches TMDB for movies. Additional query parameters are forwarded "
        "unchanged. Pagination count is TMDB's total number of pages."
    ),
    parameters=[SEARCH_QUERY, *UPSTREAM_QUERY],
    responses={200: MediaSearchResponseSerializer, **COMMON_ERRORS},
)

search_tv_schema = extend_schema(
    tags=TAGS,
    summary="Search TV shows",
    description=(
        "Searches TMDB for TV shows. Additional query parameters are forwarded "
        "unchanged. Pagination count is TMDB's total number of pages."
    ),
    parameters=[SEARCH_QUERY, *UPSTREAM_QUERY],
    responses={200: MediaSearchResponseSerializer, **COMMON_ERRORS},
)

search_schema = extend_schema(
    tags=TAGS,
    summary="Search movies and TV shows",
    description=(
        "Searches TMDB across movies and TV, excluding people from results. "
        "Additional query parameters are forwarded unchanged. "
        "Pagination count is TMDB's total number of pages."
    ),
    parameters=[SEARCH_QUERY, *UPSTREAM_QUERY],
    responses={200: MediaSearchResponseSerializer, **COMMON_ERRORS},
)

discover_movies_schema = extend_schema(
    tags=TAGS,
    summary="Discover movies",
    description=(
        "Returns movies discovered from TMDB. All query parameters, including "
        "additional TMDB discovery filters, are forwarded unchanged. "
        "Pagination count is TMDB's total number of pages."
    ),
    parameters=UPSTREAM_QUERY,
    responses={200: MediaSearchResponseSerializer, **COMMON_ERRORS},
)

discover_tv_schema = extend_schema(
    tags=TAGS,
    summary="Discover TV shows",
    description=(
        "Returns TV shows discovered from TMDB. All query parameters, including "
        "additional TMDB discovery filters, are forwarded unchanged. "
        "Pagination count is TMDB's total number of pages."
    ),
    parameters=UPSTREAM_QUERY,
    responses={200: MediaSearchResponseSerializer, **COMMON_ERRORS},
)

trending_schema = extend_schema(
    tags=TAGS,
    summary="Trending media",
    description=(
        "Returns trending TMDB items for the chosen media type and time window. "
        "media_type and time_window are case-insensitive."
    ),
    parameters=[TrendingQuerySerializer],
    responses={200: TrendingResponseSerializer, **COMMON_ERRORS},
)

genres_schema = extend_schema(
    tags=TAGS,
    summary="List genres",
    description="Returns movie and TV genres. Query parameters are forwarded to TMDB.",
    parameters=[LANGUAGE],
    responses={200: GenresResponseSerializer, **COMMON_ERRORS},
)
