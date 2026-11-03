from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema

from apps.preferences.serializers import (
    BulkSetRateSerializer,
    ErrorSerializer,
    MediaPreferenceSerializer,
    RateStatsSerializer,
    SetRateSerializer,
    TopRatedMediaQuerySerializer,
    TopRatedMediaSerializer,
    UserSummarySerializer,
)

TAGS = ["Media Preference"]


NOT_FOUND = OpenApiResponse(description="Resource not found.")
FORBIDDEN = OpenApiResponse(
    description="You do not have permission to perform this action."
)
UNAUTHORIZED = OpenApiResponse(
    description="Authentication credentials were not provided or are invalid."
)
VALIDATION_ERROR = OpenApiResponse(description="Validation error.")

MEDIA_ID_PARAM = OpenApiParameter(
    name="media_id",
    type=OpenApiTypes.STR,
    location=OpenApiParameter.PATH,
    description="String media ID, such as 301_movie or 302_tv.",
)


set_rate_schema = extend_schema(
    tags=TAGS,
    summary="Create or update a rating for a media",
    description=(
        "Upserts the authenticated user's numeric rating (1.0–5.0) for a given media. "
        "If a rating already exists for this (user, media) pair, it is updated."
    ),
    parameters=[MEDIA_ID_PARAM],
    request=SetRateSerializer,
    responses={
        200: MediaPreferenceSerializer,
        400: OpenApiResponse(ErrorSerializer, description="Invalid rate value."),
        401: UNAUTHORIZED,
        403: FORBIDDEN,
        404: NOT_FOUND,
    },
)


delete_rate_schema = extend_schema(
    tags=TAGS,
    summary="Remove the authenticated user's rating for a media",
    description="Deletes the (user, media) rating if it exists.",
    parameters=[MEDIA_ID_PARAM],
    responses={
        204: OpenApiResponse(description="Rating deleted."),
        401: UNAUTHORIZED,
        403: FORBIDDEN,
        404: NOT_FOUND,
    },
)


my_rate_for_media_schema = extend_schema(
    tags=TAGS,
    summary="Get the authenticated user's rating for a media",
    parameters=[MEDIA_ID_PARAM],
    responses={
        200: MediaPreferenceSerializer,
        401: UNAUTHORIZED,
        404: NOT_FOUND,
    },
)


my_ratings_schema = extend_schema(
    tags=TAGS,
    summary="List the authenticated user's ratings",
    responses={
        200: MediaPreferenceSerializer(many=True),
        401: UNAUTHORIZED,
    },
)


bulk_set_rates_schema = extend_schema(
    tags=TAGS,
    summary="Bulk create/update ratings for the authenticated user",
    description=(
        "Accepts `{items: [{media, rate}]}` and upserts ratings atomically. "
        "An empty list is allowed. Duplicate media use the last supplied rating, "
        "with one result per media in first-appearance order."
    ),
    request=BulkSetRateSerializer,
    responses={
        200: MediaPreferenceSerializer(many=True),
        400: VALIDATION_ERROR,
        401: UNAUTHORIZED,
        403: FORBIDDEN,
    },
)


media_rate_stats_schema = extend_schema(
    tags=TAGS,
    summary="Get rating statistics for a media",
    description="Returns average, total count, and per-value distribution.",
    parameters=[MEDIA_ID_PARAM],
    responses={
        200: RateStatsSerializer,
        404: NOT_FOUND,
    },
)


user_summary_schema = extend_schema(
    tags=TAGS,
    summary="Aggregate summary of the authenticated user's ratings",
    responses={
        200: UserSummarySerializer,
        401: UNAUTHORIZED,
    },
)


top_rated_media_schema = extend_schema(
    tags=TAGS,
    summary="List top-rated media",
    parameters=[TopRatedMediaQuerySerializer],
    responses={
        200: TopRatedMediaSerializer(many=True),
        400: VALIDATION_ERROR,
    },
)
