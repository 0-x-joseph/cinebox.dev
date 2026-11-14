from django.contrib.auth import get_user_model
from django.contrib.contenttypes.fields import GenericForeignKey
from django.contrib.contenttypes.models import ContentType
from django.db import models

from apps.notifications.managers import NotificationQuerySet

User = get_user_model()


class Notification(models.Model):
    class Type(models.TextChoices):
        FOLLOW = "follow", "Follow"
        UPVOTE = "upvote", "Post Up Vote"
        DOWNVOTE = "downvote", "Post Down Vote"
        REPLY = "reply", "Reply"
        POST_UPDATED = "post_updated", "Post edited"
        POST_DELETED = "post_deleted", "Post deleted"
        EXPORT_LINK_EMAILED = "export_link_emailed", "Export link emailed"

    recipient = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name="notification"
    )
    actor = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="notification_created",
        null=True,
        blank=True,
    )

    content_type = models.ForeignKey(
        ContentType,
        on_delete=models.CASCADE,
        limit_choices_to={"app_label__in": ["social", "users", "posts", "gdpr"]},
    )
    object_id = models.CharField(max_length=36)
    target = GenericForeignKey("content_type", "object_id")

    event_type = models.CharField(max_length=50, choices=Type.choices)
    activity_id = models.PositiveBigIntegerField(null=True, blank=True, editable=False)
    read = models.BooleanField(default=False, db_index=True)

    timestamp = models.DateTimeField(auto_now_add=True, db_index=True)

    objects = NotificationQuerySet.as_manager()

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
                condition=models.Q(activity_id__isnull=True),
                name="unique_notification_event",
            ),
            models.UniqueConstraint(
                fields=["recipient", "event_type", "content_type", "object_id"],
                condition=models.Q(actor__isnull=True),
                name="unique_system_notification_event",
            ),
            models.UniqueConstraint(
                fields=["recipient", "activity_id"],
                name="unique_notification_activity",
            ),
        ]
        indexes = [
            models.Index(fields=["recipient", "read", "timestamp"]),
            models.Index(fields=["object_id", "content_type"]),
        ]

    def __str__(self):
        actor = self.actor.username if self.actor_id else "System"
        return f"{actor} {self.event_type} {self.recipient.username}"
