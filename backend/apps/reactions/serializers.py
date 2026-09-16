from rest_framework import serializers
from apps.reactions.models import Reaction


class ReactionInputSerializer(serializers.Serializer):
    kind = serializers.ChoiceField(choices=Reaction.Kind.choices)
