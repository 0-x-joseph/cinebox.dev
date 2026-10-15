from rest_framework import serializers

from apps.reactions.models import Reaction


class ReactionInputSerializer(serializers.Serializer):
    kind = serializers.ChoiceField(choices=Reaction.Kind.choices)


class VoteInputSerializer(serializers.Serializer):
    value = serializers.ChoiceField(choices=[1, -1])


class VoteStateSerializer(serializers.Serializer):
    post_id = serializers.IntegerField()
    upvotes = serializers.IntegerField()
    downvotes = serializers.IntegerField()
    score = serializers.IntegerField()
    user_vote = serializers.IntegerField(allow_null=True)


class ReactionCountsSerializer(serializers.Serializer):
    like = serializers.IntegerField()
    dislike = serializers.IntegerField()


class MediaReactionStateSerializer(serializers.Serializer):
    media_id = serializers.CharField()
    counts = ReactionCountsSerializer()
    user_reaction = serializers.ChoiceField(
        choices=[c[0] for c in Reaction.Kind.choices], allow_null=True
    )


class BulkMediaReactionItemSerializer(serializers.Serializer):
    media_id = serializers.CharField()
    like_count = serializers.IntegerField()
    dislike_count = serializers.IntegerField()
    user_reaction = serializers.ChoiceField(
        choices=[c[0] for c in Reaction.Kind.choices], allow_null=True
    )


class BulkMediaReactionResponseSerializer(serializers.Serializer):
    results = BulkMediaReactionItemSerializer(many=True)


class BulkMediaReactionInputSerializer(serializers.Serializer):
    media_ids = serializers.ListField(
        child=serializers.CharField(), min_length=1, max_length=200
    )


class ErrorSerializer(serializers.Serializer):
    error = serializers.CharField()

    class Meta:
        ref_name = "ReactionError"
