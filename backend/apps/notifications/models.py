from django.db import models
from django.contrib.auth import get_user_model
from django.contrib.contenttypes.fields import GenericForeignKey
from django.contrib.contenttypes.models import ContentType

User = get_user_model()


class Notification(models.Model):
    class Type(models.TextChoices):
        FOLLOW = "follow", "Follow"
        LIKE = "like", "Post like"
        REPLY = "reply", "Reply"
        MENTION = "mention", "Mention"

    recipient = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name="notification"
    )
    actor = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name="notification_created"
    )

    content_type = models.ForeignKey(
        ContentType,
        on_delete=models.CASCADE,
        limit_choices_to={"app_label__in": ["social", "users", "posts"]},
    )
    # Targets are Users (uuid pk) or social objects (integer pk), so the
    # generic key has to hold either representation.
    object_id = models.CharField(max_length=36)
    target = GenericForeignKey("content_type", "object_id")

    event_type = models.CharField(max_length=50, choices=Type.choices)
    read = models.BooleanField(default=False, db_index=True)

    timestamp = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-timestamp", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=[
                    "recipient",
                    "actor",
                    "event_type",
                    "content_type",
                    "object_id",
                ],
                name="unique_notification_event",
            )
        ]
        indexes = [
            models.Index(fields=["recipient", "read", "timestamp"]),
            models.Index(fields=["object_id", "content_type"]),
        ]

    def __str__(self):
        return f"{self.actor.username} {self.event_type} {self.recipient.username}"
