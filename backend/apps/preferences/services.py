from __future__ import annotations

from django.contrib.auth.models import User
from django.db import transaction
from django.db.models import Avg, Count, Q

from apps.preferences.exceptions import InvalidRateError, MediaPreferenceNotFound
from apps.preferences.models import Media, MediaPreference


class MediaPreferenceService:
    MIN_RATE = 1.0
    MAX_RATE = 5.0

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
        return pref

    @classmethod
    @transaction.atomic
    def remove_rate(cls, user: User, media: Media) -> bool:
        deleted, _ = MediaPreference.objects.filter(user=user, media=media).delete()
        return deleted > 0

    @classmethod
    @transaction.atomic
    def bulk_set_rates(
        cls, user: User, media_rates: dict[Media, float]
    ) -> list[MediaPreference]:
        results = []
        for media, rate in media_rates.items():
            cls._validate_rate(rate)
            pref, _ = MediaPreference.objects.update_or_create(
                user=user,
                media=media,
                defaults={"rate": rate},
            )
            results.append(pref)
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
        return MediaPreference.objects.filter(
            media=media, rate__isnull=False
        ).aggregate(avg=Avg("rate"))["avg"]

    @classmethod
    def rate_count(cls, media: Media) -> int:
        return MediaPreference.objects.filter(media=media, rate__isnull=False).count()

    @classmethod
    def rate_distribution(cls, media: Media) -> dict[float, int]:
        rows = (
            MediaPreference.objects.filter(media=media, rate__isnull=False)
            .values("rate")
            .annotate(count=Count("id"))
        )
        return {row["rate"]: row["count"] for row in rows}

    @classmethod
    def top_rated_media(cls, min_votes: int = 1, limit: int = 10):
        return (
            Media.objects.annotate(
                avg_rate=Avg("rating__rate"),
                votes=Count("rating__id", filter=Q(rating__rate__isnull=False)),
            )
            .filter(votes__gte=min_votes, avg_rate__isnull=False)
            .order_by("-avg_rate", "-votes")[:limit]
        )

    @classmethod
    def user_preferences_summary(cls, user: User) -> dict:
        agg = MediaPreference.objects.filter(user=user, rate__isnull=False).aggregate(
            avg=Avg("rate"), total=Count("id")
        )
        return {
            "total_rated": agg["total"] or 0,
            "average_given": round(agg["avg"], 2) if agg["avg"] is not None else None,
        }
