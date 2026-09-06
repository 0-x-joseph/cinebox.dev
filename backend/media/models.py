from django.db import models


class Media(models.Model):

    class MediaTypeChoices(models.TextChoices):
        MOVIE = "movie", "Movie"
        TV = "tv", "TV show"

    tmdb_id = models.IntegerField(unique=True, blank=False, null=False)

    adult = models.BooleanField(default=False)

    media_type = models.CharField(max_length=10, choices=MediaTypeChoices.choices)

    title = models.CharField(max_length=255)

    overview = models.TextField()

    poster_path = models.URLField()

    backdrop_path = models.URLField()

    release_date = models.DateField()

    genres = models.JSONField(default=list)

    vote_average = models.FloatField()

    created_at = models.DateTimeField(auto_now_add=True)

    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self) -> str:
        return f"{self.title}"
