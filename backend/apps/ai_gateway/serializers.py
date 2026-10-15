from rest_framework import serializers

from apps.ai_gateway.models import Interaction


class InteractionSerializer(serializers.ModelSerializer):
    class Meta:
        model = Interaction
        fields = ["user_id", "tmdb_id", "content_type", "action", "rating_value"]

    def validate_rating_value(self, value):
        if value is not None and not 0.0 <= value <= 10.0:
            raise serializers.ValidationError("rating_value must be between 0 and 10")
        return value

    def validate(self, attrs):
        action, rating = attrs["action"], attrs.get("rating_value")
        if action == Interaction.Action.RATE and rating is None:
            raise serializers.ValidationError(
                "rating_value is required when action='rate'"
            )
        if action != Interaction.Action.RATE and rating is not None:
            raise serializers.ValidationError(
                "rating_value is only allowed when action='rate'"
            )
        return attrs
