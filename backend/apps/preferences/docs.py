from drf_spectacular.utils import OpenApiResponse, extend_schema

from apps.preferences.common import (
    FORBIDDEN,
    LIMIT_PARAM,
    MEDIA_ID_PARAM,
    MIN_VOTES_PARAM,
    NOT_FOUND,
    UNAUTHORIZED,
    VALIDATION_ERROR,
)
from apps.preferences.serializers import (
    BulkSetRateSerializer,
    ErrorSerializer,
    MediaPreferenceSerializer,
    RateStatsSerializer,
    SetRateSerializer,
    TopRatedMediaSerializer,
    UserSummarySerializer,
)

TAGS = ["Media Preference"]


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
        "Accepts a list of `{media, rate}` items and upserts each one atomically."
    ),
    request=BulkSetRateSerializer,
    responses={
        200: MediaPreferenceSerializer(many=True),
        400: VALIDATION_ERROR,
        401: UNAUTHORIZED,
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
    parameters=[MIN_VOTES_PARAM, LIMIT_PARAM],
    responses={
        200: TopRatedMediaSerializer(many=True),
        400: VALIDATION_ERROR,
    },
)
