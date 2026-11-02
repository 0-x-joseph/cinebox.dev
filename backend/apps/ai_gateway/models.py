from django.db import models
from django.utils import timezone


class Interaction(models.Model):
    class ContentType(models.TextChoices):
        MOVIE = "movie", "Movie"
        TV = "tv", "TV"

    class Action(models.TextChoices):
        VIEW = "view", "View"
        LIKE = "like", "Like"
        DISLIKE = "dislike", "Dislike"
        WATCHLIST = "watchlist", "Watchlist"
        RATE = "rate", "Rate"
        SEARCH_QUERY = "search_query", "Search Query"
        REMOVED_WATCHLIST = "removed_watchlist", "Removed Watchlist"

    user_id = models.CharField(max_length=36)
    tmdb_id = models.BigIntegerField()
    content_type = models.CharField(
        max_length=10,
        choices=ContentType.choices,
    )
    action = models.CharField(max_length=50, choices=Action.choices)
    rating_value = models.FloatField(null=True, blank=True)
    delivered = models.BooleanField(default=False, db_index=True)
    attempts = models.PositiveIntegerField(default=0)
    available_at = models.DateTimeField(default=timezone.now, db_index=True)
    claim_token = models.UUIDField(null=True, blank=True)
    claimed_until = models.DateTimeField(null=True, blank=True)
    processing = models.BooleanField(default=False)
    timestamp = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["timestamp"]
        indexes = [models.Index(fields=["delivered", "timestamp"])]

    def __str__(self):
        return f"{self.user_id} {self.action} {self.tmdb_id} {self.timestamp}"
