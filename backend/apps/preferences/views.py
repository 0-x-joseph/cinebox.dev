from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework import status

from apps.preferences.docs import (
    set_rate_schema,
    delete_rate_schema,
    my_rate_for_media_schema,
    my_ratings_schema,
    bulk_set_rates_schema,
    media_rate_stats_schema,
    user_summary_schema,
    top_rated_media_schema,
)
from apps.preferences.models import Media
from apps.preferences.serializers import (
    MediaPreferenceSerializer,
    SetRateSerializer,
    BulkSetRateSerializer,
    RateStatsSerializer,
    UserSummarySerializer,
    TopRatedMediaSerializer,
)
from apps.preferences.services import MediaPreferenceService
from apps.preferences.exceptions import InvalidRateError, MediaPreferenceNotFound


@set_rate_schema
@api_view(["POST"])
@permission_classes([IsAuthenticated])
def set_rate_view(request, media_id):
    try:
        media = Media.objects.get(pk=media_id)
    except Media.DoesNotExist:
        return Response({"error": "Media not found."}, status=status.HTTP_404_NOT_FOUND)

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
    try:
        media = Media.objects.get(pk=media_id)
    except Media.DoesNotExist:
        return Response({"error": "Media not found."}, status=status.HTTP_404_NOT_FOUND)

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
    try:
        media = Media.objects.get(pk=media_id)
    except Media.DoesNotExist:
        return Response({"error": "Media not found."}, status=status.HTTP_404_NOT_FOUND)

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

    media_ids = [item["media"] for item in serializer.validated_data["items"]]
    media_map = Media.objects.in_bulk(media_ids)

    media_rates = {}
    for item in serializer.validated_data["items"]:
        media = media_map.get(item["media"])
        if media is None:
            return Response(
                {"error": f"Media {item['media']} not found."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        media_rates[media] = item["rate"]

    try:
        prefs = MediaPreferenceService.bulk_set_rates(request.user, media_rates)
    except InvalidRateError as e:
        return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)

    return Response(MediaPreferenceSerializer(prefs, many=True).data)


@media_rate_stats_schema
@api_view(["GET"])
@permission_classes([])
def media_rate_stats_view(request, media_id):
    try:
        media = Media.objects.get(pk=media_id)
    except Media.DoesNotExist:
        return Response({"error": "Media not found."}, status=status.HTTP_404_NOT_FOUND)

    data = {
        "average": MediaPreferenceService.average_rate(media),
        "count": MediaPreferenceService.rate_count(media),
        "distribution": MediaPreferenceService.rate_distribution(media),
    }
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
    try:
        min_votes = int(request.query_params.get("min_votes", 1))
        limit = int(request.query_params.get("limit", 10))
    except ValueError:
        return Response(
            {"error": "min_votes and limit must be integers."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    qs = MediaPreferenceService.top_rated_media(min_votes=min_votes, limit=limit)
    data = [
        {"id": m.id, "title": m.title, "avg_rate": m.avg_rate, "votes": m.votes}
        for m in qs
    ]
    return Response(TopRatedMediaSerializer(data, many=True).data)
