"""Models for GDPR data export."""

import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone


class ExportRequest(models.Model):

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        READY = "ready", "Ready"
        FAILED = "failed", "Failed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="export_requests",
    )
    status = models.CharField(
        max_length=10, choices=Status.choices, default=Status.PENDING, db_index=True
    )
    storage_key = models.CharField(max_length=500, blank=True, default="")
    size_bytes = models.BigIntegerField(null=True, blank=True)
    expires_at = models.DateTimeField(db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    error = models.TextField(blank=True, default="")

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["user", "status"])]

    def __str__(self):
        return f"ExportRequest({self.user_id}, {self.status})"

    @property
    def is_expired(self) -> bool:
        return timezone.now() >= self.expires_at

    def mark_ready(self, storage_key: str, size_bytes: int) -> None:
        self.status = self.Status.READY
        self.storage_key = storage_key
        self.size_bytes = size_bytes
        self.completed_at = timezone.now()
        self.error = ""
        self.save(
            update_fields=[
                "status",
                "storage_key",
                "size_bytes",
                "completed_at",
                "error",
            ]
        )

    def mark_failed(self, error: str) -> None:
        self.status = self.Status.FAILED
        self.error = error[:2000]
        self.completed_at = timezone.now()
        self.save(update_fields=["status", "error", "completed_at"])
