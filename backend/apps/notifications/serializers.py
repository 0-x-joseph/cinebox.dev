from rest_framework import serializers
from apps.notifications.models import Notification


class NotificationSerializer(serializers.ModelSerializer):
    target_url = serializers.SerializerMethodField()
    actor_username = serializers.CharField(source="actor.username")
    event_type_label = serializers.CharField(source="get_event_type_display")

    class Meta:
        model = Notification
        fields = [
            "id",
            "actor_username",
            "event_type_label",
            "read",
            "target_url",
            "timestamp",
        ]

    def get_target_url(self, obj):
        return obj.get_target_url()
