from __future__ import annotations

from django.contrib.auth.models import User
from django.db import transaction
from django.db.models import Avg, Count, Q

from core.cache import cache_delete, cached, params_hash

from apps.activity.choices import EventType
from apps.activity.services import log
from apps.preferences.exceptions import InvalidRateError, MediaPreferenceNotFound
from apps.preferences.models import Media, MediaPreference

CACHE_VERSION = "v1"
MEDIA_STATS_TTL = 60 * 5
USER_SUMMARY_TTL = 60 * 5
TOP_RATED_TTL = 60 * 2


def _media_stats_key(media_id):
    return f"pref:{CACHE_VERSION}:media:{media_id}:stats"


def _media_avg_key(media_id):
    return f"pref:{CACHE_VERSION}:media:{media_id}:avg"


def _media_count_key(media_id):
    return f"pref:{CACHE_VERSION}:media:{media_id}:count"


def _media_dist_key(media_id):
    return f"pref:{CACHE_VERSION}:media:{media_id}:dist"


def _user_summary_key(user_id):
    return f"pref:{CACHE_VERSION}:user:{user_id}:summary"


def _top_rated_key(params_hash_value):
    return f"pref:{CACHE_VERSION}:top:{params_hash_value}"


def _all_media_keys(media_id):
    return [
        _media_stats_key(media_id),
        _media_avg_key(media_id),
        _media_count_key(media_id),
        _media_dist_key(media_id),
    ]


class MediaPreferenceService:
    MIN_RATE = 1.0
    MAX_RATE = 5.0

    @classmethod
    def _invalidate_media(cls, media_id):
        for key in _all_media_keys(media_id):
            cache_delete(key)

    @classmethod
    def _invalidate_user(cls, user_id):
        cache_delete(_user_summary_key(user_id))

    @classmethod
    def _validate_rate(cls, rate):
        if rate is None:
            return
        if not (cls.MIN_RATE <= float(rate) <= cls.MAX_RATE):
            raise InvalidRateError(
                f"Rate must be between {cls.MIN_RATE} and {cls.MAX_RATE}."
            )

    @classmethod
    @transaction.atomic
    def set_rate(cls, user: User, media: Media, rate: float) -> MediaPreference:
        cls._validate_rate(rate)
        pref, _ = MediaPreference.objects.update_or_create(
            user=user,
            media=media,
            defaults={"rate": rate},
        )
        cls._invalidate_media(media.id)
        cls._invalidate_user(user.id)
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
    def remove_rate(cls, user: User, media: Media) -> bool:
        deleted, _ = MediaPreference.objects.filter(user=user, media=media).delete()
        if deleted:
            cls._invalidate_media(media.id)
            cls._invalidate_user(user.id)
            log(
                user,
                EventType.RATE_REMOVED,
                {
                    "media_id": media.id,
                    "tmdb_id": media.tmdb_id,
                    "media_type": media.media_type,
                },
            )
        return deleted > 0

    @classmethod
    @transaction.atomic
    def bulk_set_rates(
        cls, user: User, media_rates: dict[Media, float]
    ) -> list[MediaPreference]:
        results = []
        touched_media_ids = []
        for media, rate in media_rates.items():
            cls._validate_rate(rate)
            pref, _ = MediaPreference.objects.update_or_create(
                user=user,
                media=media,
                defaults={"rate": rate},
            )
            results.append(pref)
            touched_media_ids.append(media.id)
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

        for mid in touched_media_ids:
            cls._invalidate_media(mid)
        cls._invalidate_user(user.id)
        return results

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
        def loader():
            return MediaPreference.objects.filter(
                media=media, rate__isnull=False
            ).aggregate(avg=Avg("rate"))["avg"]

        return cached(_media_avg_key(media.id), MEDIA_STATS_TTL, loader)

    @classmethod
    def rate_count(cls, media: Media) -> int:
        def loader():
            return MediaPreference.objects.filter(
                media=media, rate__isnull=False
            ).count()

        return cached(_media_count_key(media.id), MEDIA_STATS_TTL, loader)

    @classmethod
    def rate_distribution(cls, media: Media) -> dict[float, int]:
        def loader():
            rows = (
                MediaPreference.objects.filter(media=media, rate__isnull=False)
                .values("rate")
                .annotate(count=Count("id"))
            )
            return {row["rate"]: row["count"] for row in rows}

        return cached(_media_dist_key(media.id), MEDIA_STATS_TTL, loader)

    @classmethod
    def media_stats(cls, media: Media) -> dict:
        def loader():
            agg = MediaPreference.objects.filter(
                media=media, rate__isnull=False
            ).aggregate(avg=Avg("rate"), total=Count("id"))

            rows = (
                MediaPreference.objects.filter(media=media, rate__isnull=False)
                .values("rate")
                .annotate(count=Count("id"))
            )
            return {
                "average": agg["avg"],
                "count": agg["total"] or 0,
                "distribution": {row["rate"]: row["count"] for row in rows},
            }

        return cached(_media_stats_key(media.id), MEDIA_STATS_TTL, loader)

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

        key = _top_rated_key(params_hash({"min_votes": min_votes, "limit": limit}))
        return cached(key, TOP_RATED_TTL, loader)

    @classmethod
    def user_preferences_summary(cls, user: User) -> dict:
        def loader():
            agg = MediaPreference.objects.filter(
                user=user, rate__isnull=False
            ).aggregate(avg=Avg("rate"), total=Count("id"))
            return {
                "total_rated": agg["total"] or 0,
                "average_given": (
                    round(agg["avg"], 2) if agg["avg"] is not None else None
                ),
            }

        return cached(_user_summary_key(user.id), USER_SUMMARY_TTL, loader)
