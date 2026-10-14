from rest_framework.serializers import (
    BooleanField,
    CharField,
    DateField,
    DictField,
    FloatField,
    IntegerField,
    ListField,
    ModelSerializer,
    Serializer,
)

from .models import Media


class MediaSerializer(ModelSerializer):
    id = CharField(required=False)
    overview = CharField(allow_null=True, required=False)
    poster_path = CharField(allow_null=True, required=False)
    backdrop_path = CharField(allow_null=True, required=False)
    release_date = DateField(allow_null=True, required=False)
    vote_average = FloatField(allow_null=True, required=False)

    class Meta:
        model = Media
        fields = "__all__"

    def to_internal_value(self, data):
        for field in [
            "overview",
            "poster_path",
            "backdrop_path",
            "release_date",
            "vote_average",
        ]:
            if data.get(field) == "":
                data[field] = None
        return super().to_internal_value(data)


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


class CastMemberSerializer(Serializer):
    id = IntegerField()
    name = CharField()
    character = CharField(allow_blank=True)
    profile_path = CharField(allow_null=True)


class TrailerSerializer(Serializer):
    name = CharField()
    key = CharField(help_text="YouTube video ID")
    official = BooleanField()


class WatchProviderSerializer(Serializer):
    id = IntegerField()
    name = CharField()
    logo_path = CharField(allow_null=True)


class MediaDetailSerializer(MediaSerializer):
    extras_available = BooleanField(read_only=True)
    tagline = CharField(read_only=True)
    runtime = IntegerField(
        read_only=True, allow_null=True, help_text="Minutes; episode runtime for TV"
    )
    directors = ListField(child=CharField(), read_only=True)
    creators = ListField(child=CharField(), read_only=True)
    cast = CastMemberSerializer(many=True, read_only=True)
    trailers = TrailerSerializer(many=True, read_only=True)
    recommendations = MediaSearchItemSerializer(many=True, read_only=True)
    watch_providers = DictField(
        child=DictField(child=WatchProviderSerializer(many=True)),
        read_only=True,
        help_text=(
            "Country code → flatrate/rent/buy/free/ads. JustWatch attribution required."
        ),
    )
    languages = ListField(child=CharField(), read_only=True)
    studios = ListField(child=CharField(), read_only=True)
