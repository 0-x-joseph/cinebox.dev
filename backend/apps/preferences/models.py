from django.contrib.auth import get_user_model
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from apps.media.models import Media

User = get_user_model()


class MediaPreference(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="user_rating")
    media = models.ForeignKey(Media, on_delete=models.CASCADE, related_name="rating")
    # validate from 1 to 5
    rate = models.FloatField(
        null=True,
        blank=True,
        validators=[MinValueValidator(1.0), MaxValueValidator(5.0)],
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "media"], name="unique_user_media"),
        ]
        indexes = [
            models.Index(fields=["media", "rate"]),
        ]
