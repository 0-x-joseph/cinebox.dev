from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import NotFound
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.preferences.docs import (
    bulk_set_rates_schema,
    delete_rate_schema,
    media_rate_stats_schema,
    my_rate_for_media_schema,
    my_ratings_schema,
    set_rate_schema,
    top_rated_media_schema,
    user_summary_schema,
)
from apps.preferences.exceptions import (
    InvalidRateError,
    MediaPreferenceNotFound,
    PreferenceMediaNotFound,
)
from apps.preferences.serializers import (
    BulkSetRateSerializer,
    MediaPreferenceSerializer,
    RateStatsSerializer,
    SetRateSerializer,
    TopRatedMediaQuerySerializer,
    TopRatedMediaSerializer,
    UserSummarySerializer,
)
from apps.preferences.services import MediaPreferenceService


def _media_or_404(media_id):
    try:
        return MediaPreferenceService.get_media(media_id)
    except PreferenceMediaNotFound:
        raise NotFound({"error": "Media not found."}) from None


@set_rate_schema
@api_view(["POST"])
@permission_classes([IsAuthenticated])
def set_rate_view(request, media_id):
    media = _media_or_404(media_id)

    serializer = SetRateSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)

    try:
        pref = MediaPreferenceService.set_rate(
            user=request.user,
            media=media,
            rate=serializer.validated_data["rate"],
        )
    except InvalidRateError as e:
        return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)

    return Response(MediaPreferenceSerializer(pref).data)


@delete_rate_schema
@api_view(["DELETE"])
@permission_classes([IsAuthenticated])
def delete_rate_view(request, media_id):
    media = _media_or_404(media_id)

    removed = MediaPreferenceService.remove_rate(request.user, media)
    if not removed:
        return Response(
            {"error": "Rating not found."}, status=status.HTTP_404_NOT_FOUND
        )
    return Response(status=status.HTTP_204_NO_CONTENT)


@my_ratings_schema
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def my_ratings_view(request):
    qs = MediaPreferenceService.list_by_user(request.user)
    return Response(MediaPreferenceSerializer(qs, many=True).data)


@my_rate_for_media_schema
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def my_rate_for_media_view(request, media_id):
    media = _media_or_404(media_id)

    try:
        pref = MediaPreferenceService.get_rate(request.user, media)
    except MediaPreferenceNotFound:
        return Response({"error": "No rating found."}, status=status.HTTP_404_NOT_FOUND)
    return Response(MediaPreferenceSerializer(pref).data)


@bulk_set_rates_schema
@api_view(["POST"])
@permission_classes([IsAuthenticated])
def bulk_set_rates_view(request):
    serializer = BulkSetRateSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)

    try:
        prefs = MediaPreferenceService.set_rates_from_items(
            request.user, serializer.validated_data["items"]
        )
    except (InvalidRateError, PreferenceMediaNotFound) as e:
        return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)

    return Response(MediaPreferenceSerializer(prefs, many=True).data)


@media_rate_stats_schema
@api_view(["GET"])
@permission_classes([])
def media_rate_stats_view(request, media_id):
    media = _media_or_404(media_id)
    data = MediaPreferenceService.media_stats(media)
    return Response(RateStatsSerializer(data).data)


@user_summary_schema
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def user_summary_view(request):
    data = MediaPreferenceService.user_preferences_summary(request.user)
    return Response(UserSummarySerializer(data).data)


@top_rated_media_schema
@api_view(["GET"])
@permission_classes([])
def top_rated_media_view(request):
    query = TopRatedMediaQuerySerializer(data=request.query_params)
    query.is_valid(raise_exception=True)
    media = MediaPreferenceService.top_rated_media(**query.validated_data)
    return Response(TopRatedMediaSerializer(media, many=True).data)
