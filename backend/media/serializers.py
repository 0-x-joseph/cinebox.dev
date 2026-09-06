from rest_framework.serializers import (
    CharField,
    IntegerField,
    ModelSerializer,
    Serializer,
)

from .models import Media


class MediaSerializer(ModelSerializer):

    class Meta:
        model = Media
        fields = "__all__"


class MediaSearchItemSerializer(Serializer):
    tmdb_id = IntegerField(help_text="TMDB ID of the media item")
    media_type = CharField(help_text="Type of media: movie or tv")
    title = CharField(allow_null=True, help_text="Title (name for TV shows)")
    poster_path = CharField(
        allow_null=True, help_text="Absolute URL to the poster image"
    )


class MediaSearchResponseSerializer(Serializer):
    """Paginated-ish search/discover response shape from TMDB."""

    page = IntegerField(help_text="Current page number")
    total_pages = IntegerField(help_text="Total number of pages available")
    results = MediaSearchItemSerializer(many=True)


class TrendingResponseSerializer(Serializer):
    results = MediaSearchItemSerializer(many=True)


class GenreSerializer(Serializer):
    id = IntegerField(help_text="Genre ID")
    name = CharField(help_text="Genre name")


class GenresResponseSerializer(Serializer):
    movies = GenreSerializer(many=True)
    tv = GenreSerializer(many=True)
