import logging
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone

from apps.activity.choices import EventType
from apps.activity.services import log
from apps.users.services import UserService
from apps.watchlists.models import Watchlist, WatchlistItem
from core.cache import CACHE_VERSION, cached_namespace, invalidate_namespaces

logger = logging.getLogger("trans")
User = get_user_model()

CACHE_PREFIX = f"watchlists:{CACHE_VERSION}"
STATS_TTL = 60
PUBLIC_TTL = 5 * 60
TRENDING_TTL = 15 * 60
NAMESPACE_TTL = 60 * 60 * 24 * 30
_PUBLIC_LIMITS = (20, 50, 100)
_UNSET = object()


class WatchlistService:
    @classmethod
    def invalidate(cls, watchlist_ids=(), *, discovery=True):
        scopes = [f"watchlist:{pk}" for pk in watchlist_ids]
        if discovery:
            scopes.append("discovery")
        invalidate_namespaces(CACHE_PREFIX, scopes, NAMESPACE_TTL)

    @classmethod
    def _lock_owner(cls, user):
        User.objects.select_for_update().only("pk").get(pk=user.pk)

    @classmethod
    def _validate_choice(cls, value, choices, field):
        if value not in choices.values:
            raise ValidationError(
                f"Invalid {field} '{value}'. Must be one of: "
                f"{', '.join(choices.values)}"
            )

    @classmethod
    def _save(cls, instance, *, update_fields=None):
        try:
            with transaction.atomic():
                instance.save(update_fields=update_fields)
        except IntegrityError as exc:
            cause = exc.__cause__
            constraint = (
                getattr(getattr(cause, "diag", None), "constraint_name", "") or ""
            )
            if isinstance(instance, Watchlist):
                duplicate = constraint == "unique_watchlist_name_per_user" or str(
                    cause
                ) == (
                    "UNIQUE constraint failed: watchlists_watchlist.user_id, "
                    "watchlists_watchlist.name"
                )
                message = f"You already have a watchlist named '{instance.name}'."
            else:
                duplicate = constraint.startswith(
                    "watchlists_watchlistitem_watchlist_id_media_id_"
                ) or str(cause) == (
                    "UNIQUE constraint failed: watchlists_watchlistitem.watchlist_id, "
                    "watchlists_watchlistitem.media_id"
                )
                message = "Media already exists in the destination watchlist."
            if not duplicate:
                raise
            raise ValidationError(message) from exc
        return instance

    @classmethod
    def _owned(cls, user, watchlist_id, *, hide=False):
        queryset = Watchlist.objects.select_for_update()
        if hide:
            return get_object_or_404(queryset, pk=watchlist_id, user=user)
        watchlist = get_object_or_404(queryset, pk=watchlist_id)
        if watchlist.user_id != user.pk:
            raise PermissionDenied("You don't own this watchlist.")
        return watchlist

    @classmethod
    def get_watchlist_detail(cls, watchlist_id, viewer, *, include_items=True):
        queryset = Watchlist.objects.with_owner()
        if include_items:
            queryset = queryset.with_item_count().with_items()
        watchlist = get_object_or_404(queryset, pk=watchlist_id)
        if not Watchlist.objects.filter(pk=watchlist_id).visible_to(viewer).exists():
            raise PermissionDenied("You don't have access to this watchlist.")
        return watchlist

    @classmethod
    @transaction.atomic
    def get_default_watchlist(cls, user):
        cls._lock_owner(user)
        existing = Watchlist.objects.owned_by(user).filter(is_default=True).first()
        if existing is not None:
            return existing
        names = set(Watchlist.objects.owned_by(user).values_list("name", flat=True))
        name, suffix = "My Watchlist", 2
        while name in names:
            name = f"My Watchlist {suffix}"
            suffix += 1
        return Watchlist.objects.create(user=user, name=name, is_default=True)

    @classmethod
    @transaction.atomic
    def create_watchlist(cls, user, name, description="", visibility="private"):
        cls._lock_owner(user)
        cls._validate_choice(visibility, Watchlist.Visibility, "visibility")
        watchlist = cls._save(
            Watchlist(
                user=user, name=name, description=description, visibility=visibility
            )
        )
        log(
            user,
            EventType.WATCHLIST_CREATED,
            {"watchlist_id": watchlist.pk, "name": name, "visibility": visibility},
        )
        logger.info(
            "Creating watchlist",
            extra={
                "user.id": str(user.pk),
                "watchlist.name": name,
                "watchlist.visibility": visibility,
            },
        )
        return watchlist

    @classmethod
    @transaction.atomic
    def update_watchlist(cls, user, watchlist_id, **fields):
        cls._lock_owner(user)
        watchlist = cls._owned(user, watchlist_id)
        visibility = fields.get("visibility")
        if visibility is not None:
            cls._validate_choice(visibility, Watchlist.Visibility, "visibility")
        changes = []
        for key, value in fields.items():
            if key in {"name", "description", "visibility"} and value is not None:
                setattr(watchlist, key, value)
                changes.append(key)
        cls._save(watchlist)
        log(
            user,
            EventType.WATCHLIST_UPDATED,
            {"watchlist_id": watchlist.pk, "changes": changes},
        )
        return watchlist

    @classmethod
    @transaction.atomic
    def delete_watchlist(cls, user, watchlist_id):
        cls._lock_owner(user)
        watchlist = cls._owned(user, watchlist_id)
        if watchlist.is_default:
            raise ValidationError("You cannot delete your default watchlist.")
        log(
            user,
            EventType.WATCHLIST_DELETED,
            {"watchlist_id": watchlist.pk, "name": watchlist.name},
        )
        watchlist.delete()
        return True

    @classmethod
    @transaction.atomic
    def set_default_watchlist(cls, user, watchlist_id):
        cls._lock_owner(user)
        watchlist = cls._owned(user, watchlist_id, hide=True)
        Watchlist.objects.owned_by(user).filter(is_default=True).exclude(
            pk=watchlist.pk
        ).update(is_default=False)
        watchlist.is_default = True
        watchlist.save(update_fields=["is_default"])
        return watchlist

    @classmethod
    @transaction.atomic
    def add_to_watchlist(cls, user, media, watchlist_id=None, status="plan_to_watch"):
        cls._lock_owner(user)
        cls._validate_choice(status, WatchlistItem.Status, "status")
        watchlist = (
            cls._owned(user, watchlist_id)
            if watchlist_id
            else cls.get_default_watchlist(user)
        )
        item, created = WatchlistItem.objects.get_or_create(
            watchlist=watchlist, media=media, defaults={"status": status}
        )
        if created:
            logger.info(
                "Added media to watchlist",
                extra={
                    "user.id": str(user.pk),
                    "movie.id": str(media.pk),
                    "watchlist.id": str(watchlist.pk),
                },
            )
            log(
                user,
                EventType.WATCHLIST_ITEM_ADDED,
                {"watchlist_id": watchlist.pk, "media_id": media.pk, "status": status},
            )
        return item, created

    @classmethod
    @transaction.atomic
    def remove_from_watchlist(cls, user, media, watchlist_id=None):
        cls._lock_owner(user)
        items = WatchlistItem.objects.for_user(user).for_media(media)
        if watchlist_id:
            watchlist = cls._owned(user, watchlist_id)
            items = items.for_watchlist(watchlist)
        watchlist_ids = list(items.values_list("watchlist_id", flat=True))
        deleted, _ = items.delete()
        if deleted:
            logger.info(
                "Removed media from watchlists",
                extra={
                    "user.id": str(user.pk),
                    "movie.id": str(media.pk),
                    "watchlist.ids": [str(pk) for pk in watchlist_ids],
                },
            )
            log(
                user,
                EventType.WATCHLIST_ITEM_REMOVED,
                {"media_id": media.pk, "watchlist_id": watchlist_ids},
            )
        return deleted > 0

    @classmethod
    @transaction.atomic
    def update_item_status(cls, user, media, status, watchlist_id=None):
        cls._lock_owner(user)
        cls._validate_choice(status, WatchlistItem.Status, "status")
        items = WatchlistItem.objects.for_user(user).for_media(media)
        if watchlist_id:
            cls._owned(user, watchlist_id)
            items = items.for_watchlist_id(watchlist_id)
        item = items.select_for_update().recently_added().first()
        if item is None:
            raise ValidationError("This media is not in your watchlist.")
        old_status = item.status
        item.status = status
        item.save(update_fields=["status", "updated_at"])
        log(
            user,
            EventType.WATCHLIST_STATUS_CHANGED,
            {
                "media_id": media.pk,
                "watchlist_id": item.watchlist_id,
                "old_status": old_status,
                "new_status": status,
            },
        )
        return item

    @classmethod
    @transaction.atomic
    def move_item_to_watchlist(cls, user, media, from_watchlist_id, to_watchlist_id):
        cls._lock_owner(user)
        source = cls._owned(user, from_watchlist_id, hide=True)
        destination = cls._owned(user, to_watchlist_id, hide=True)
        item = get_object_or_404(
            WatchlistItem.objects.select_for_update(), watchlist=source, media=media
        )
        if WatchlistItem.objects.for_watchlist(destination).for_media(media).exists():
            raise ValidationError("Media already exists in the destination watchlist.")
        item.watchlist = destination
        cls._save(item, update_fields=["watchlist", "updated_at"])
        log(
            user,
            EventType.WATCHLIST_ITEM_MOVED,
            {
                "media_id": media.pk,
                "from_watchlist_id": source.pk,
                "to_watchlist_id": destination.pk,
            },
        )
        return item

    @classmethod
    def get_user_watchlists(cls, user, viewer=_UNSET):
        if viewer is _UNSET:
            viewer = user
        return (
            Watchlist.objects.owned_by(user)
            .visible_to(viewer)
            .with_owner()
            .with_item_count()
            .default_first()
        )

    @classmethod
    def get_user_public_watchlists(cls, owner, viewer=None):
        UserService.enforce_profile_content_access(owner, viewer)
        return (
            Watchlist.objects.owned_by(owner)
            .public()
            .with_owner()
            .with_item_count()
            .newest()
        )

    @classmethod
    def get_watchlist_items(
        cls, watchlist_id, viewer, status=None, ordering="-added_at"
    ):
        cls.get_watchlist_detail(watchlist_id, viewer, include_items=False)
        items = WatchlistItem.objects.for_watchlist_id(watchlist_id).with_media()
        if status:
            items = items.with_status(status)
        return items.order_by(ordering, "-pk")

    @classmethod
    def _discovery(cls, queryset, *, ttl, params, cacheable):
        def load():
            return list(queryset.values_list("pk", flat=True))

        ids = (
            cached_namespace(CACHE_PREFIX, "discovery", ttl, load, params=params)
            if cacheable
            else load()
        )
        rows = Watchlist.objects.public().with_owner().with_item_count().in_bulk(ids)
        return [rows[pk] for pk in ids if pk in rows]

    @classmethod
    def get_public_watchlists(cls, limit=50, exclude_user=None):
        queryset = Watchlist.objects.public().recently_updated()
        if exclude_user is not None:
            queryset = queryset.exclude_user(exclude_user)
        return cls._discovery(
            queryset[:limit],
            ttl=PUBLIC_TTL,
            params={"kind": "public", "limit": limit},
            cacheable=limit in _PUBLIC_LIMITS and exclude_user is None,
        )

    @classmethod
    def get_trending_watchlists(cls, days=7, limit=20):
        queryset = Watchlist.objects.public().trending_since(
            timezone.now() - timedelta(days=days)
        )
        return cls._discovery(
            queryset[:limit],
            ttl=TRENDING_TTL,
            params={"kind": "trending", "days": days, "limit": limit},
            cacheable=days in (7, 30) and limit in _PUBLIC_LIMITS,
        )

    @classmethod
    def get_watchlists_containing(cls, media, viewer=None, limit=20):
        return (
            Watchlist.objects.containing(media)
            .visible_to(viewer)
            .with_owner()
            .with_item_count()
            .default_first()[:limit]
        )

    @classmethod
    def get_user_watchlist_status_for_media(cls, user, media):
        item = (
            WatchlistItem.objects.for_user(user)
            .for_media(media)
            .recently_added()
            .first()
        )
        if item is None:
            return {"in_watchlist": False, "status": None, "watchlist_id": None}
        return {
            "in_watchlist": True,
            "status": item.status,
            "watchlist_id": item.watchlist_id,
            "item_id": item.pk,
        }

    @classmethod
    def get_watchlist_stats(cls, watchlist_id, viewer):
        cls.get_watchlist_detail(watchlist_id, viewer, include_items=False)
        items = WatchlistItem.objects.for_watchlist_id(watchlist_id)
        return cached_namespace(
            CACHE_PREFIX, f"watchlist:{watchlist_id}", STATS_TTL, items.statistics
        )

    @classmethod
    def is_media_in_user_watchlist(cls, user, media, watchlist_id=None):
        items = WatchlistItem.objects.for_user(user).for_media(media)
        if watchlist_id:
            items = items.for_watchlist_id(watchlist_id)
        return items.exists()

    @classmethod
    @transaction.atomic
    def toggle_watchlist_item(
        cls,
        user,
        media,
        watchlist_id=None,
        status="plan_to_watch",
        *,
        validate_add=None,
    ):
        cls._lock_owner(user)
        if cls.is_media_in_user_watchlist(user, media):
            cls.remove_from_watchlist(user, media)
            return {"in_watchlist": False}
        if validate_add is not None:
            fields = validate_add()
            watchlist_id = fields.get("watchlist_id")
            status = fields["status"]
        item, _ = cls.add_to_watchlist(user, media, watchlist_id, status)
        return {"in_watchlist": True, "item_id": item.pk}

    @classmethod
    def search_user_watchlists(cls, user, query, viewer=_UNSET):
        return cls.get_user_watchlists(user, viewer).search(query)

    @classmethod
    def search_in_watchlist(cls, watchlist_id, viewer, query):
        cls.get_watchlist_detail(watchlist_id, viewer, include_items=False)
        return (
            WatchlistItem.objects.for_watchlist_id(watchlist_id)
            .search(query)
            .with_media()
            .recently_added()
        )
