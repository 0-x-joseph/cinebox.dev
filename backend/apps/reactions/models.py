from django.db import models
from django.contrib.auth import get_user_model
from apps.media.models import Media

User = get_user_model()


class Reaction(models.Model):
    class Kind(models.TextChoices):
        LIKE = "like", "Like"
        DISLIKE = "dislike", "Dislike"

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="reactions")
    kind = models.CharField(max_length=10, choices=Kind.choices, db_index=True)

    media = models.ForeignKey(Media, on_delete=models.CASCADE)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = [["user", "media"]]
        indexes = [
            models.Index(fields=["media", "kind"]),
        ]

    def __str__(self):
        return f"{self.user.username} {self.kind} {self.media.title}"
