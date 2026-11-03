from rest_framework import serializers

from apps.preferences.models import MediaPreference
from apps.preferences.services import MediaPreferenceService


class MediaPreferenceSerializer(serializers.ModelSerializer):
    media_title = serializers.CharField(source="media.title", read_only=True)

    class Meta:
        model = MediaPreference
        fields = ["id", "media", "media_title", "rate", "created_at", "updated_at"]
        read_only_fields = ["id", "created_at", "updated_at"]


class SetRateSerializer(serializers.Serializer):
    rate = serializers.FloatField(
        min_value=MediaPreferenceService.MIN_RATE,
        max_value=MediaPreferenceService.MAX_RATE,
    )


class BulkSetRateItemSerializer(SetRateSerializer):
    media = serializers.CharField()


class BulkSetRateSerializer(serializers.Serializer):
    items = BulkSetRateItemSerializer(many=True)


class TopRatedMediaQuerySerializer(serializers.Serializer):
    min_votes = serializers.IntegerField(
        default=1, help_text="Minimum number of votes required."
    )
    limit = serializers.IntegerField(
        default=10,
        min_value=0,
        help_text="Maximum number of results to return; zero returns an empty list.",
    )

    def to_internal_value(self, data):
        try:
            values = {
                name: int(data.get(name, field.default))
                for name, field in self.fields.items()
            }
        except TypeError, ValueError, OverflowError:
            raise serializers.ValidationError(
                {"error": "min_votes and limit must be integers."}
            ) from None
        return super().to_internal_value(values)


class RateStatsSerializer(serializers.Serializer):
    average = serializers.FloatField(allow_null=True)
    count = serializers.IntegerField()
    distribution = serializers.DictField(child=serializers.IntegerField())


class UserSummarySerializer(serializers.Serializer):
    total_rated = serializers.IntegerField()
    average_given = serializers.FloatField(allow_null=True)


class TopRatedMediaSerializer(serializers.Serializer):
    id = serializers.CharField()
    title = serializers.CharField()
    avg_rate = serializers.FloatField()
    votes = serializers.IntegerField()


class ErrorSerializer(serializers.Serializer):
    error = serializers.CharField()

    class Meta:
        ref_name = "PreferenceError"
