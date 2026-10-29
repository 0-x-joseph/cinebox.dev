import logging
from datetime import timedelta

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, models, transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone

from apps.activity.choices import EventType
from apps.activity.services import log
from apps.users.services import enforce_profile_content_access
from apps.watchlists.models import Watchlist, WatchlistItem
from core.cache import cache_delete, cached

logger = logging.getLogger("trans")

TTL_TINY = 30
TTL_SHORT = 60
TTL_MEDIUM = 5 * 60
TTL_LONG = 15 * 60

_PUBLIC_LIMITS = [20, 50, 100]
_UNSET = object()


def _k_user_lists(user_id, viewer_id):
    return f"watchlist:v1:user:{user_id}:lists:{viewer_id or 'anon'}"


def _k_detail(watchlist_id):
    return f"watchlist:v1:detail:{watchlist_id}"


def _k_items(watchlist_id, status):
    return f"watchlist:v1:items:{watchlist_id}:{status or 'all'}"


def _k_stats(watchlist_id):
    return f"watchlist:v1:stats:{watchlist_id}"


def _k_public(limit):
    return f"watchlist:v1:public:{limit}"


def _k_trending(days, limit):
    return f"watchlist:v1:trending:{days}:{limit}"


def _k_containing(media_id, viewer_id):
    return f"watchlist:v1:media:{media_id}:containing:{viewer_id or 'anon'}"


def _k_button(user_id, media_id):
    return f"watchlist:v1:user:{user_id}:media:{media_id}:button"


class WatchlistService:
    """Watchlist workflows, activity logging, and cache invalidation."""

    @classmethod
    def _invalidate_watchlist(cls, watchlist_id, user_id=None):
        cache_delete(_k_detail(watchlist_id))
        cache_delete(_k_stats(watchlist_id))
        for status in [None, "plan_to_watch", "watching", "completed", "dropped"]:
            cache_delete(_k_items(watchlist_id, status))
        if user_id:
            # Clear owner view and anon view; other viewers expire via TTL.
            cache_delete(_k_user_lists(user_id, user_id))
            cache_delete(_k_user_lists(user_id, None))

    @classmethod
    def _invalidate_public(cls):
        for limit in _PUBLIC_LIMITS:
            cache_delete(_k_public(limit))
            cache_delete(_k_trending(7, limit))
            cache_delete(_k_trending(30, limit))

    @classmethod
    def _invalidate_button(cls, user_id, media_id):
        cache_delete(_k_button(user_id, media_id))
        cache_delete(_k_containing(media_id, None))
        cache_delete(_k_containing(media_id, user_id))
        cache_delete(_k_user_lists(user_id, user_id))

    @classmethod
    def create_watchlist(cls, user, name, description="", visibility="private"):
        logger.info(
            "Creating watchlist",
            extra={
                "user.id": str(user.id),
                "watchlist.name": name,
                "watchlist.visibility": visibility,
            },
        )

        if not visibility or visibility not in dict(Watchlist.Visibility.choices):
            raise ValidationError(
                f"Invalid visibility '{visibility}'. Must be one of: "
                f"{', '.join(dict(Watchlist.Visibility.choices).keys())}"
            )

        if Watchlist.objects.filter(user=user, name=name).exists():
            raise ValidationError(f"You already have a watchlist named '{name}'.")

        try:
            watchlist = Watchlist.objects.create(
                user=user, name=name, description=description, visibility=visibility
            )
        except IntegrityError:
            logger.error(
                "IntegrityError creating watchlist",
                exc_info=True,
                extra={"user.id": str(user.id), "watchlist.name": name},
            )
            raise ValidationError(f"You already have a watchlist named '{name}'.")

        log(
            user=user,
            event_type=EventType.WATCHLIST_CREATED,
            properties={
                "watchlist_id": watchlist.id,
                "name": name,
                "visibility": visibility,
            },
        )

        cls._invalidate_watchlist(watchlist.id, user.id)
        cls._invalidate_public()
        return watchlist

    @classmethod
    def update_watchlist(cls, user, watchlist_id, **fields):
        watchlist = get_object_or_404(Watchlist, id=watchlist_id)

        if watchlist.user != user:
            logger.warning(
                "Unauthorized watchlist update",
                extra={"user.id": str(user.id), "watchlist.id": str(watchlist_id)},
            )
            raise PermissionDenied("You don't own this watchlist.")

        if "visibility" in fields and fields.get("visibility"):
            visibility = fields["visibility"]
            if visibility not in dict(Watchlist.Visibility.choices):
                raise ValidationError(
                    f"Invalid visibility '{visibility}'. Must be one of: "
                    f"{', '.join(dict(Watchlist.Visibility.choices).keys())}"
                )

        allowed = {"name", "description", "visibility"}
        changes = []
        for key, value in fields.items():
            if key in allowed and value is not None:
                setattr(watchlist, key, value)
                changes.append(key)
        if "name" in changes:
            if (
                Watchlist.objects.filter(user=user, name=watchlist.name)
                .exclude(id=watchlist.id)
                .exists()
            ):
                raise ValidationError(
                    f"You already have a watchlist named '{watchlist.name}'."
                )
        try:
            watchlist.save()
        except IntegrityError:
            logger.error(
                "IntegrityError updating watchlist",
                exc_info=True,
                extra={
                    "user.id": str(user.id),
                    "watchlist.id": str(watchlist_id),
                    "watchlist.name": watchlist.name,
                },
            )
            raise ValidationError(
                f"You already have a watchlist named '{watchlist.name}'."
            )

        log(
            user=user,
            event_type=EventType.WATCHLIST_UPDATED,
            properties={"watchlist_id": watchlist.id, "changes": changes},
        )

        cls._invalidate_watchlist(watchlist.id, user.id)
        cls._invalidate_public()
        return watchlist

    @classmethod
    def delete_watchlist(cls, user, watchlist_id):
        watchlist = get_object_or_404(Watchlist, id=watchlist_id)

        if watchlist.user != user:
            raise PermissionDenied("You don't own this watchlist.")
        if watchlist.is_default:
            raise ValidationError("You cannot delete your default watchlist.")

        log(
            user=user,
            event_type=EventType.WATCHLIST_DELETED,
            properties={"watchlist_id": watchlist.id, "name": watchlist.name},
        )

        watchlist.delete()
        cls._invalidate_watchlist(watchlist_id, user.id)
        cls._invalidate_public()
        return True

    @classmethod
    def set_default_watchlist(cls, user, watchlist_id):
        watchlist = get_object_or_404(Watchlist, id=watchlist_id, user=user)

        with transaction.atomic():
            old_default_ids = list(
                Watchlist.objects.select_for_update()
                .filter(user=user, is_default=True)
                .exclude(id=watchlist.id)
                .values_list("id", flat=True)
            )
            Watchlist.objects.filter(user=user, is_default=True).exclude(
                id=watchlist.id
            ).update(is_default=False)
            watchlist.is_default = True
            watchlist.save(update_fields=["is_default"])

        cls._invalidate_watchlist(watchlist.id, user.id)
        for old_id in old_default_ids:
            cls._invalidate_watchlist(old_id, user.id)
        return watchlist

    @classmethod
    def add_to_watchlist(cls, user, media, watchlist_id=None, status="plan_to_watch"):
        if status not in dict(WatchlistItem.Status.choices):
            raise ValidationError(
                f"Invalid status '{status}'. Must be one of: "
                f"{', '.join(dict(WatchlistItem.Status.choices).keys())}"
            )

        if watchlist_id:
            watchlist = get_object_or_404(Watchlist, id=watchlist_id)
            if watchlist.user != user:
                raise PermissionDenied("You don't own this watchlist.")
        else:
            watchlist = Watchlist.objects.get_default_for(user)

        item, created = WatchlistItem.objects.get_or_create(
            watchlist=watchlist, media=media, defaults={"status": status}
        )

        if created:
            logger.info(
                "Added media to watchlist",
                extra={
                    "user.id": str(user.id),
                    "movie.id": str(media.id),
                    "watchlist.id": str(watchlist.id),
                },
            )
            log(
                user=user,
                event_type=EventType.WATCHLIST_ITEM_ADDED,
                properties={
                    "watchlist_id": watchlist.id,
                    "media_id": media.id,
                    "status": status,
                },
            )

            cls._invalidate_watchlist(watchlist.id, user.id)
            cls._invalidate_public()
            cls._invalidate_button(user.id, media.id)

        return item, created

    @classmethod
    def remove_from_watchlist(cls, user, media, watchlist_id=None):
        if watchlist_id:
            watchlist = get_object_or_404(Watchlist, id=watchlist_id)
            if watchlist.user_id != user.id:
                raise PermissionDenied("You don't own this watchlist.")
            deleted, _ = WatchlistItem.objects.filter(
                watchlist=watchlist, media=media
            ).delete()
            if deleted:
                cls._invalidate_watchlist(watchlist.id, user.id)
            watchlist_ids = [watchlist.id]
        else:
            watchlist_ids = list(
                WatchlistItem.objects.filter(
                    watchlist__user=user, media=media
                ).values_list("watchlist_id", flat=True)
            )
            deleted, _ = WatchlistItem.objects.filter(
                watchlist__user=user, media=media
            ).delete()
            for watchlist_id in watchlist_ids:
                cls._invalidate_watchlist(watchlist_id, user.id)

        if deleted:
            logger.info(
                "Removed media from watchlists",
                extra={
                    "user.id": str(user.id),
                    "movie.id": str(media.id),
                    "watchlist.ids": [str(pk) for pk in watchlist_ids],
                },
            )
            log(
                user=user,
                event_type=EventType.WATCHLIST_ITEM_REMOVED,
                properties={"media_id": media.id, "watchlist_id": watchlist_ids},
            )
            cls._invalidate_public()
            cls._invalidate_button(user.id, media.id)

        return deleted > 0

    @classmethod
    def update_item_status(cls, user, media, status, watchlist_id=None):
        if status not in dict(WatchlistItem.Status.choices):
            raise ValidationError(
                f"Invalid status '{status}'. Must be one of: "
                f"{', '.join(dict(WatchlistItem.Status.choices).keys())}"
            )

        queryset = WatchlistItem.objects.filter(watchlist__user=user, media=media)
        if watchlist_id:
            queryset = queryset.filter(watchlist_id=watchlist_id)

        item = queryset.first()
        if not item:
            raise ValidationError("This media is not in your watchlist.")

        old_status = item.status
        item.status = status
        item.save(update_fields=["status", "updated_at"])

        log(
            user=user,
            event_type=EventType.WATCHLIST_STATUS_CHANGED,
            properties={
                "media_id": media.id,
                "watchlist_id": item.watchlist_id,
                "old_status": old_status,
                "new_status": status,
            },
        )

        cls._invalidate_watchlist(item.watchlist_id, user.id)
        cls._invalidate_button(user.id, media.id)
        return item

    @classmethod
    def move_item_to_watchlist(cls, user, media, from_watchlist_id, to_watchlist_id):
        source = get_object_or_404(Watchlist, id=from_watchlist_id, user=user)
        destination = get_object_or_404(Watchlist, id=to_watchlist_id, user=user)
        item = get_object_or_404(WatchlistItem, watchlist=source, media=media)

        if WatchlistItem.objects.filter(watchlist=destination, media=media).exists():
            raise ValidationError("Media already exists in the destination watchlist.")

        item.watchlist = destination
        item.save(update_fields=["watchlist", "updated_at"])

        log(
            user=user,
            event_type=EventType.WATCHLIST_ITEM_MOVED,
            properties={
                "media_id": media.id,
                "from_watchlist_id": source.id,
                "to_watchlist_id": destination.id,
            },
        )

        cls._invalidate_watchlist(source.id, user.id)
        cls._invalidate_watchlist(destination.id, user.id)
        cls._invalidate_public()
        cls._invalidate_button(user.id, media.id)
        return item

    @classmethod
    def _currently_visible(cls, rows, viewer):
        if not rows:
            return rows
        allowed = set(
            Watchlist.objects.filter(pk__in=[row.pk for row in rows])
            .visible_to(viewer)
            .values_list("pk", flat=True)
        )
        return [row for row in rows if row.pk in allowed]

    @classmethod
    def get_user_watchlists(cls, user, viewer=_UNSET):
        if viewer is _UNSET:
            viewer = user
        viewer_id = getattr(viewer, "id", None)
        key = _k_user_lists(user.id, viewer_id)

        def load():
            return list(
                Watchlist.objects.owned_by(user)
                .visible_to(viewer)
                .default_first()
                .with_item_count()
            )

        return cls._currently_visible(cached(key, TTL_MEDIUM, load), viewer)

    @classmethod
    def get_user_public_watchlists(cls, owner, viewer=None):
        enforce_profile_content_access(owner, viewer)
        return (
            Watchlist.objects.owned_by(owner)
            .public()
            .with_owner()
            .with_item_count()
            .order_by("-created_at", "-pk")
        )

    @classmethod
    def get_watchlist_detail(cls, watchlist_id, viewer):
        key = _k_detail(watchlist_id)

        def load():
            return get_object_or_404(
                Watchlist.objects.with_owner().with_items(), id=watchlist_id
            )

        watchlist = cached(key, TTL_MEDIUM, load)
        if not Watchlist.objects.filter(pk=watchlist_id).visible_to(viewer).exists():
            raise PermissionDenied("You don't have access to this watchlist.")
        return watchlist

    @classmethod
    def get_watchlist_items(
        cls, watchlist_id, viewer, status=None, ordering="-added_at"
    ):
        cls.get_watchlist_detail(watchlist_id, viewer)
        key = _k_items(watchlist_id, status)

        def load():
            queryset = WatchlistItem.objects.for_watchlist_id(watchlist_id).with_media()
            if status:
                queryset = queryset.with_status(status)
            return list(queryset.order_by(ordering))

        return cached(key, TTL_SHORT, load)

    @classmethod
    def get_public_watchlists(cls, limit=50, exclude_user=None):
        def load():
            queryset = (
                Watchlist.objects.public()
                .with_owner()
                .with_item_count()
                .recently_updated()
            )
            if exclude_user:
                queryset = queryset.exclude_user(exclude_user)
            return list(queryset[:limit])

        if limit not in _PUBLIC_LIMITS or exclude_user is not None:
            return load()
        return cached(_k_public(limit), TTL_MEDIUM, load)

    @classmethod
    def get_trending_watchlists(cls, days=7, limit=20):
        def load():
            cutoff = timezone.now() - timedelta(days=days)
            return list(
                Watchlist.objects.public()
                .with_owner()
                .with_item_count()
                .annotate(
                    recent_additions=models.Count(
                        "items", filter=models.Q(items__added_at__gte=cutoff)
                    )
                )
                .filter(recent_additions__gt=0)
                .order_by("-recent_additions")[:limit]
            )

        if (days, limit) not in [(7, value) for value in _PUBLIC_LIMITS] + [
            (30, value) for value in _PUBLIC_LIMITS
        ]:
            return load()
        return cached(_k_trending(days, limit), TTL_LONG, load)

    @classmethod
    def get_watchlists_containing(cls, media, viewer=None, limit=20):
        viewer_id = getattr(viewer, "id", None)
        key = _k_containing(media.id, viewer_id)

        def load():
            queryset = Watchlist.objects.filter(items__media=media)
            queryset = queryset.visible_to(viewer) if viewer else queryset.public()
            return list(queryset.with_owner().with_item_count().distinct()[:limit])

        return cls._currently_visible(cached(key, TTL_MEDIUM, load), viewer)

    @classmethod
    def get_user_watchlist_status_for_media(cls, user, media):
        key = _k_button(user.id, media.id)

        def load():
            item = WatchlistItem.objects.for_user(user).for_media(media).first()
            if not item:
                return {"in_watchlist": False, "status": None, "watchlist_id": None}
            return {
                "in_watchlist": True,
                "status": item.status,
                "watchlist_id": item.watchlist_id,
                "item_id": item.id,
            }

        return cached(key, TTL_TINY, load)

    @classmethod
    def get_watchlist_stats(cls, watchlist_id, viewer):
        cls.get_watchlist_detail(watchlist_id, viewer)
        key = _k_stats(watchlist_id)

        def load():
            rows = (
                WatchlistItem.objects.for_watchlist_id(watchlist_id)
                .values("status")
                .annotate(count=models.Count("id"))
            )
            result = {
                "plan_to_watch": 0,
                "watching": 0,
                "completed": 0,
                "dropped": 0,
                "total": 0,
            }
            for row in rows:
                result[row["status"]] = row["count"]
                result["total"] += row["count"]
            return result

        return cached(key, TTL_SHORT, load)

    @classmethod
    def is_media_in_user_watchlist(cls, user, media, watchlist_id=None):
        state = cls.get_user_watchlist_status_for_media(user, media)
        if not state["in_watchlist"]:
            return False
        if watchlist_id:
            return state["watchlist_id"] == watchlist_id
        return True

    @classmethod
    def toggle_watchlist_item(
        cls, user, media, watchlist_id=None, status="plan_to_watch"
    ):
        if cls.is_media_in_user_watchlist(user, media):
            cls.remove_from_watchlist(user, media)
            return {"in_watchlist": False}
        item, _ = cls.add_to_watchlist(user, media, watchlist_id, status)
        return {"in_watchlist": True, "item_id": item.id}

    @classmethod
    def search_user_watchlists(cls, user, query, viewer=_UNSET):
        if viewer is _UNSET:
            viewer = user
        return (
            Watchlist.objects.owned_by(user)
            .visible_to(viewer)
            .filter(
                models.Q(name__icontains=query) | models.Q(description__icontains=query)
            )
            .default_first()
            .with_item_count()
        )

    @classmethod
    def search_in_watchlist(cls, watchlist_id, viewer, query):
        cls.get_watchlist_detail(watchlist_id, viewer)
        return (
            WatchlistItem.objects.for_watchlist_id(watchlist_id)
            .filter(media__title__icontains=query)
            .with_media()
            .order_by("-added_at")
        )
