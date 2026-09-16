from django.db import models


class Media(models.Model):

    class MediaTypeChoices(models.TextChoices):
        MOVIE = "movie", "Movie"
        TV = "tv", "TV show"

    id = models.CharField(max_length=32, primary_key=True, db_index=True)

    tmdb_id = models.IntegerField(blank=False, null=False)

    adult = models.BooleanField(default=False)

    media_type = models.CharField(max_length=10, choices=MediaTypeChoices.choices)

    title = models.CharField(max_length=255)

    overview = models.TextField(blank=True, null=True)

    poster_path = models.URLField(blank=True, null=True)

    backdrop_path = models.URLField(blank=True, null=True)

    release_date = models.DateField(blank=True, null=True)

    genres = models.JSONField(default=list)

    vote_average = models.FloatField(blank=True, null=True)

    created_at = models.DateTimeField(auto_now_add=True)

    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["tmdb_id", "media_type"], name="unique_tmdb_media_type"
            )
        ]
        indexes = [models.Index(fields=["tmdb_id", "media_type"])]

    def __str__(self) -> str:
        return f"{self.title}"

    def save(self, *args, **kwargs):
        if self.id is None or self.id == "":
            self.id = f"{self.tmdb_id}_{self.media_type}"
        super().save(*args, **kwargs)
