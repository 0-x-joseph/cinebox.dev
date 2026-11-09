from django.conf import settings
from django.db import models

from apps.watchlists.managers import (
    WatchlistItemQuerySet,
    WatchlistQuerySet,
)


class Watchlist(models.Model):
    class Visibility(models.TextChoices):
        PUBLIC = "public", "Public"
        PRIVATE = "private", "Private"
        FOLLOWERS_ONLY = "followers_only", "Followers Only"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="watchlists",
        db_index=True,
    )
    name = models.CharField(max_length=100)
    description = models.TextField(blank=True, null=True)
    visibility = models.CharField(
        max_length=20,
        choices=Visibility.choices,
        default=Visibility.PRIVATE,
        db_index=True,
    )
    is_default = models.BooleanField(default=False)
    media = models.ManyToManyField(
        "media.Media", through="WatchlistItem", related_name="in_watchlists", blank=True
    )
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = WatchlistQuerySet.as_manager()

    class Meta:
        ordering = ["-is_default", "-updated_at"]
        constraints = [
            # A user can only have ONE default watchlist
            models.UniqueConstraint(
                fields=["user"],
                condition=models.Q(is_default=True),
                name="unique_default_watchlist_per_user",
            ),
            # No duplicate names per user
            models.UniqueConstraint(
                fields=["user", "name"], name="unique_watchlist_name_per_user"
            ),
        ]
        indexes = [
            models.Index(fields=["user", "-updated_at"]),
            models.Index(fields=["visibility", "-updated_at"]),
        ]

    def __str__(self):
        return f"{self.user.username} - {self.name} ({self.visibility})"


class WatchlistItem(models.Model):
    class Status(models.TextChoices):
        PLAN_TO_WATCH = "plan_to_watch", "Plan to Watch"
        WATCHING = "watching", "Watching"
        COMPLETED = "completed", "Completed"
        DROPPED = "dropped", "Dropped"

    watchlist = models.ForeignKey(
        Watchlist, on_delete=models.CASCADE, related_name="items"
    )
    media = models.ForeignKey(
        "media.Media", on_delete=models.CASCADE, related_name="watchlist_items"
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PLAN_TO_WATCH,
        db_index=True,
    )
    added_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = WatchlistItemQuerySet.as_manager()

    class Meta:
        unique_together = [["watchlist", "media"]]
        ordering = ["-added_at"]
        indexes = [
            models.Index(fields=["watchlist", "status", "-added_at"]),
            models.Index(fields=["media", "-added_at"]),
        ]

    def __str__(self):
        return f"{self.watchlist.name} - {self.media} ({self.status})"
