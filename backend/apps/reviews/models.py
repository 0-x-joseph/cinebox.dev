from django.db import models
from django.contrib.auth import get_user_model
from apps.media.models import Media

User = get_user_model()


class Review(models.Model):

    class Rating(models.IntegerChoices):
        ONE = 1, "1"
        TWO = 2, "2"
        THREE = 3, "3"
        FOUR = 4, "4"
        FIVE = 5, "5"

    media = models.ForeignKey(Media, on_delete=models.CASCADE, related_name="reviews")

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="reviews")

    content = models.TextField()

    rating = models.PositiveIntegerField(choices=Rating.choices, null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["user", "media"], name="unique_user_media_reviews"
            )
        ]
        indexes = [
            models.Index(fields=["user", "created_at"]),
            models.Index(fields=["media", "created_at"]),
        ]

    def __str__(self):
        return f"{self.user} -> {self.media} ({self.rating})"
