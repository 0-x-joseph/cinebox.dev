from django.contrib.auth import get_user_model
from django.db import models
from django.utils import timezone

from apps.activity.choices import EventType
from apps.activity.managers import ActivityQuerySet

User = get_user_model()


class Activity(models.Model):
    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="activities",
        db_index=True,
        null=True,
        blank=True,
    )
    session = models.CharField(max_length=200, db_index=True, null=True, blank=True)

    event_type = models.CharField(max_length=100, choices=EventType.choices)

    timestamp = models.DateTimeField(db_index=True, default=timezone.now)

    properties = models.JSONField(default=dict)
    context = models.JSONField(default=dict)

    objects = ActivityQuerySet.as_manager()

    class Meta:
        ordering = ["-timestamp"]
        indexes = [
            models.Index(fields=["user", "-timestamp"]),
            models.Index(fields=["event_type", "-timestamp"]),
        ]

    def __str__(self):
        return f"{self.event_type} by {self.user or 'anonymous'} at {self.timestamp}"
