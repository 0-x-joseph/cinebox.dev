from django.core.exceptions import ValidationError
from django.db import models
from django.contrib.auth import get_user_model

User = get_user_model()


class Follow(models.Model):
    follower = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name="following_relations"
    )

    following = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name="follower_relations"
    )

    created_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ["follower", "following"]
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["follower", "-created_at"]),
            models.Index(fields=["following", "-created_at"]),
        ]

    def clean(self):
        if self.follower == self.following:
            raise ValidationError("Users cannot follow themselves.")

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.follower.username} follows {self.following.username}"


class Block(models.Model):
    blocker = models.ForeignKey(User, on_delete=models.CASCADE)
    blocked = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name="blocker_by"
    )
    reason = models.CharField(max_length=255, blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["blocker", "blocked"], name="unique_block"),
            models.CheckConstraint(
                condition=~models.Q(blocker=models.F("blocked")), name="no_self_block"
            ),
        ]

        indexes = [models.Index(fields=["blocker"]), models.Index(fields=["blocked"])]

    def __str__(self) -> str:
        return f"{self.blocker_id} -> {self.blocked_id}"
