from uuid import UUID

from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema_field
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


@extend_schema_field(OpenApiTypes.UUID)
class AIConversationIdField(serializers.CharField):
    pass


class AIChatRequestSerializer(serializers.Serializer):
    message = serializers.CharField(trim_whitespace=False)
    conversation_id = AIConversationIdField(
        required=False, allow_null=True, allow_blank=True
    )

    def validate_message(self, value):
        if not value.strip():
            raise serializers.ValidationError("Message cannot be empty.")
        return value

    def validate_conversation_id(self, value):
        if value is None or not value.strip():
            return None
        try:
            UUID(value.strip())
        except ValueError as exc:
            raise serializers.ValidationError("Must be a valid UUID.") from exc
        return value.strip()


class AIRecommendationRequestSerializer(serializers.Serializer):
    tmdb_id = serializers.IntegerField(min_value=1)
    content_type = serializers.ChoiceField(
        choices=Interaction.ContentType.choices, required=False
    )
    title = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    overview = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    genre_ids = serializers.ListField(
        child=serializers.IntegerField(), required=False, allow_null=True
    )
    poster_path = serializers.CharField(
        required=False, allow_blank=True, allow_null=True
    )
    release_date = serializers.CharField(
        required=False, allow_blank=True, allow_null=True
    )


class AICoverSeedSerializer(serializers.Serializer):
    tmdb_id = serializers.IntegerField(min_value=1)
    content_type = serializers.ChoiceField(
        choices=Interaction.ContentType.choices, required=False
    )
    poster_path = serializers.CharField(
        required=False, allow_blank=True, allow_null=True
    )


class AICoverRequestSerializer(serializers.Serializer):
    items = AICoverSeedSerializer(many=True, min_length=1, max_length=3)

    def validate_items(self, items):
        keys = [(item["tmdb_id"], item.get("content_type", "movie")) for item in items]
        if len(set(keys)) != len(keys):
            raise serializers.ValidationError("Seed items must be distinct.")
        return items


class AIInteractionRequestSerializer(serializers.Serializer):
    tmdb_id = serializers.IntegerField(min_value=1)
    content_type = serializers.ChoiceField(
        choices=Interaction.ContentType.choices, required=False
    )
    action = serializers.ChoiceField(
        choices=[
            *Interaction.Action.values,
            "liked_review",
            "downvote_comment",
            "edit_review",
            "delete_review",
            "comment",
        ]
    )
    rating_value = serializers.FloatField(
        required=False, allow_null=True, min_value=0, max_value=10
    )

    def validate_rating_value(self, value):
        if value is not None and not 0 <= value <= 10:
            raise serializers.ValidationError("rating_value must be between 0 and 10")
        return value

    def validate(self, attrs):
        action, rating = attrs["action"], attrs.get("rating_value")
        if action == "rate" and rating is None:
            raise serializers.ValidationError(
                "rating_value is required when action='rate'"
            )
        if action != "rate" and rating is not None:
            raise serializers.ValidationError(
                "rating_value is only allowed when action='rate'"
            )
        return attrs


class AIRecommendationQuerySerializer(serializers.Serializer):
    limit = serializers.IntegerField(required=False, min_value=1, max_value=50)
    offset = serializers.IntegerField(required=False, min_value=0)


class AIDataImportQuerySerializer(serializers.Serializer):
    format = serializers.ChoiceField(choices=["json", "csv", "xml"], required=False)


class AIDataExportQuerySerializer(AIDataImportQuerySerializer):
    data_type = serializers.ChoiceField(
        choices=["all", "interactions", "conversations"], required=False
    )


class AIAnalyticsQuerySerializer(serializers.Serializer):
    content_type = serializers.ChoiceField(
        choices=Interaction.ContentType.choices, required=False
    )
    start_year = serializers.IntegerField(
        required=False, min_value=1900, max_value=2100
    )
    end_year = serializers.IntegerField(required=False, min_value=1900, max_value=2100)
    min_votes = serializers.IntegerField(required=False, min_value=0)


class AIAnalyticsExportQuerySerializer(AIAnalyticsQuerySerializer):
    format = serializers.ChoiceField(choices=["json", "csv"], required=False)


class AIRecommendationItemSerializer(serializers.Serializer):
    tmdb_id = serializers.IntegerField()
    content_type = serializers.CharField()
    title = serializers.CharField()
    poster_path = serializers.CharField(allow_null=True)
    score = serializers.FloatField()
    reason = serializers.CharField(allow_null=True)
    match_type = serializers.CharField()


class AIRecommendationResponseSerializer(serializers.Serializer):
    results = AIRecommendationItemSerializer(many=True)
    source = serializers.CharField()


class AIInteractionResponseSerializer(serializers.Serializer):
    status = serializers.CharField()
    interaction_id = serializers.IntegerField()


class AIImportResponseSerializer(serializers.Serializer):
    status = serializers.CharField()
    imported_interactions = serializers.IntegerField()
    imported_conversations = serializers.IntegerField()
