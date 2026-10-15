from rest_framework import serializers

from .models import MediaPreference


class MediaPreferenceSerializer(serializers.ModelSerializer):
    media_title = serializers.CharField(source="media.title", read_only=True)

    class Meta:
        model = MediaPreference
        fields = ["id", "media", "media_title", "rate", "created_at", "updated_at"]
        read_only_fields = ["id", "created_at", "updated_at"]


class SetRateSerializer(serializers.Serializer):
    rate = serializers.FloatField(min_value=1.0, max_value=5.0)


class BulkSetRateItemSerializer(serializers.Serializer):
    media = serializers.CharField()
    rate = serializers.FloatField(min_value=1.0, max_value=5.0)


class BulkSetRateSerializer(serializers.Serializer):
    items = BulkSetRateItemSerializer(many=True)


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
