from django.contrib.contenttypes.fields import GenericForeignKey
from django.contrib.contenttypes.models import ContentType
from django.db import models


class SeedBatch(models.Model):
    label = models.SlugField(max_length=32, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    cleaned_at = models.DateTimeField(null=True, blank=True)
    configuration = models.JSONField(default=dict)

    def __str__(self):
        return self.label


class SeedRecord(models.Model):
    """Ownership ledger: reused real records are never registered here."""

    batch = models.ForeignKey(
        SeedBatch, on_delete=models.CASCADE, related_name="records"
    )
    content_type = models.ForeignKey(ContentType, on_delete=models.CASCADE)
    object_id = models.CharField(max_length=150)
    target = GenericForeignKey("content_type", "object_id")

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["content_type", "object_id"], name="unique_seed_owned_object"
            )
        ]

    def __str__(self):
        return f"{self.batch.label}: {self.content_type} #{self.object_id}"
