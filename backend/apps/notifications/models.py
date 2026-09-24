from django.db import models
from django.contrib.auth import get_user_model
from apps.activity.choices import EventType
from django.contrib.contenttypes.fields import GenericForeignKey
from django.contrib.contenttypes.models import ContentType

User = get_user_model()


class Notification(models.Model):
    recipient = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name="notification"
    )
    actor = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name="notification_created"
    )

    content_type = models.ForeignKey(
        ContentType,
        on_delete=models.CASCADE,
        limit_choices_to={"app_label__in": ["social", "users"]},
    )
    # Targets are Users (uuid pk) or social objects (integer pk), so the
    # generic key has to hold either representation.
    object_id = models.CharField(max_length=36)
    target = GenericForeignKey("content_type", "object_id")

    event_type = models.CharField(max_length=50, choices=EventType.choices)
    read = models.BooleanField(default=False, db_index=True)

    timestamp = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-timestamp"]
        indexes = [
            models.Index(fields=["recipient", "read", "timestamp"]),
            models.Index(fields=["object_id", "content_type"]),
        ]

    def __str__(self):
        return f"{self.actor.username} {self.event_type} {self.recipient.username}"

    def get_target_url(self, target=None):
        return f"http://localhost:8000/api/v1/users/{self.recipient.username}"
