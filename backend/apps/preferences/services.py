from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Avg, Count, Q

from apps.activity.choices import EventType
from apps.activity.services import log
from apps.media.models import Media
from apps.preferences.exceptions import (
    InvalidRateError,
    MediaPreferenceNotFound,
    PreferenceMediaNotFound,
)
from apps.preferences.models import MediaPreference
from core.cache import (
    CACHE_VERSION,
    cached_namespace,
    invalidate_namespaces,
)

CACHE_PREFIX = f"pref:{CACHE_VERSION}"
MEDIA_STATS_TTL = 60 * 5
USER_SUMMARY_TTL = 60 * 5
TOP_RATED_TTL = 60 * 2
NAMESPACE_TTL = 60 * 60 * 24 * 30

User = get_user_model()


class MediaPreferenceService:
    MIN_RATE = 1.0
    MAX_RATE = 5.0

    @classmethod
    def _invalidate(cls, *, media_ids=(), user_id=None):
        media_ids = tuple(dict.fromkeys(media_ids))
        scopes = [f"media:{media_id}" for media_id in media_ids]
        if media_ids:
            scopes.append("top")
        if user_id is not None:
            scopes.append(f"user:{user_id}")
        invalidate_namespaces(f"pref:{CACHE_VERSION}", scopes, NAMESPACE_TTL)

    @classmethod
    def _invalidate_media(cls, media_id):
        cls._invalidate(media_ids=(media_id,))

    @classmethod
    def _invalidate_user(cls, user_id):
        cls._invalidate(user_id=user_id)

    @classmethod
    def get_media(cls, media_id) -> Media:
        try:
            return Media.objects.get(pk=media_id)
        except Media.DoesNotExist:
            raise PreferenceMediaNotFound(media_id) from None

    @classmethod
    def _validate_rate(cls, rate):
        if rate is None:
            return
        try:
            valid = cls.MIN_RATE <= float(rate) <= cls.MAX_RATE
        except TypeError, ValueError, OverflowError:
            valid = False
        if not valid:
            raise InvalidRateError(
                f"Rate must be between {cls.MIN_RATE} and {cls.MAX_RATE}."
            )

    @classmethod
    def _write_rate(cls, user, media, rate):
        cls._validate_rate(rate)
        pref, _ = MediaPreference.objects.update_or_create(
            user=user, media=media, defaults={"rate": rate}
        )
        log(
            user,
            EventType.MEDIA_RATED,
            {
                "media_id": media.id,
                "tmdb_id": media.tmdb_id,
                "media_type": media.media_type,
                "rating": rate,
            },
        )
        return pref

    @classmethod
    @transaction.atomic
    def set_rate(cls, user: User, media: Media, rate: float) -> MediaPreference:
        pref = cls._write_rate(user, media, rate)
        cls._invalidate(media_ids=(media.id,), user_id=user.id)
        return pref

    @classmethod
    @transaction.atomic
    def remove_rate(cls, user: User, media: Media) -> bool:
        deleted, _ = MediaPreference.objects.filter(user=user, media=media).delete()
        if deleted:
            log(
                user,
                EventType.RATE_REMOVED,
                {
                    "media_id": media.id,
                    "tmdb_id": media.tmdb_id,
                    "media_type": media.media_type,
                },
            )
            cls._invalidate(media_ids=(media.id,), user_id=user.id)
        return deleted > 0

    @classmethod
    @transaction.atomic
    def bulk_set_rates(
        cls, user: User, media_rates: dict[Media, float]
    ) -> list[MediaPreference]:
        results = [
            cls._write_rate(user, media, rate) for media, rate in media_rates.items()
        ]
        cls._invalidate(media_ids=(media.id for media in media_rates), user_id=user.id)
        return results

    @classmethod
    def set_rates_from_items(cls, user, items):
        media_map = Media.objects.in_bulk([item["media"] for item in items])
        media_rates = {}
        for item in items:
            media = media_map.get(item["media"])
            if media is None:
                raise PreferenceMediaNotFound(item["media"])
            media_rates[media] = item["rate"]
        return cls.bulk_set_rates(user, media_rates)

    @classmethod
    def get_rate(cls, user: User, media: Media) -> MediaPreference:
        try:
            return MediaPreference.objects.get(user=user, media=media)
        except MediaPreference.DoesNotExist:
            raise MediaPreferenceNotFound(
                f"No rating from user {user.id} for media {media.id}."
            )

    @classmethod
    def get_rate_or_none(cls, user: User, media: Media) -> MediaPreference | None:
        return MediaPreference.objects.filter(user=user, media=media).first()

    @classmethod
    def list_by_user(cls, user: User):
        return MediaPreference.objects.filter(user=user).select_related("media")

    @classmethod
    def list_by_media(cls, media: Media):
        return MediaPreference.objects.filter(media=media).select_related("user")

    @classmethod
    def average_rate(cls, media: Media) -> float | None:
        return cls.media_stats(media)["average"]

    @classmethod
    def rate_count(cls, media: Media) -> int:
        return cls.media_stats(media)["count"]

    @classmethod
    def rate_distribution(cls, media: Media) -> dict[float, int]:
        return cls.media_stats(media)["distribution"]

    @classmethod
    def media_stats(cls, media: Media) -> dict:
        def loader():
            ratings = MediaPreference.objects.filter(media=media, rate__isnull=False)
            aggregate = ratings.aggregate(avg=Avg("rate"), total=Count("id"))
            distribution = ratings.values("rate").annotate(count=Count("id"))
            return {
                "average": aggregate["avg"],
                "count": aggregate["total"] or 0,
                "distribution": {row["rate"]: row["count"] for row in distribution},
            }

        return cached_namespace(
            CACHE_PREFIX, f"media:{media.id}", MEDIA_STATS_TTL, loader
        )

    @classmethod
    def top_rated_media(cls, min_votes: int = 1, limit: int = 10):
        def loader():
            return list(
                Media.objects.annotate(
                    avg_rate=Avg("rating__rate"),
                    votes=Count("rating__id", filter=Q(rating__rate__isnull=False)),
                )
                .filter(votes__gte=min_votes, avg_rate__isnull=False)
                .order_by("-avg_rate", "-votes")[:limit]
            )

        return cached_namespace(
            CACHE_PREFIX,
            "top",
            TOP_RATED_TTL,
            loader,
            params={"min_votes": min_votes, "limit": limit},
        )

    @classmethod
    def user_preferences_summary(cls, user: User) -> dict:
        def loader():
            aggregate = MediaPreference.objects.filter(
                user=user, rate__isnull=False
            ).aggregate(avg=Avg("rate"), total=Count("id"))
            return {
                "total_rated": aggregate["total"] or 0,
                "average_given": (
                    round(aggregate["avg"], 2) if aggregate["avg"] is not None else None
                ),
            }

        return cached_namespace(
            CACHE_PREFIX, f"user:{user.id}", USER_SUMMARY_TTL, loader
        )
