from django.db import models

from apps.social.models import Block


class WatchlistQuerySet(models.QuerySet):
    def public(self):
        return self.filter(visibility="public")

    def private(self):
        return self.filter(visibility="private")

    def followers_only(self):
        return self.filter(visibility="followers_only")

    def visible_to(self, viewer):
        if not viewer or not viewer.is_authenticated:
            return self.public()
        return self.filter(
            models.Q(user=viewer)
            | models.Q(visibility="public")
            | models.Q(
                visibility="followers_only", user__follower_relations__follower=viewer
            )
            & ~models.Q(
                user__in=Block.objects.filter(blocker=viewer).values("blocked_id")
            )
            & ~models.Q(
                user__in=Block.objects.filter(blocked=viewer).values("blocker_id")
            )
        ).distinct()

    def owned_by(self, user):
        return self.filter(user=user)

    def exclude_user(self, user):
        return self.exclude(user=user)

    def with_items(self):
        from apps.watchlists.models import WatchlistItem

        return self.prefetch_related(
            models.Prefetch(
                "items", queryset=WatchlistItem.objects.select_related("media")
            )
        )

    def with_item_count(self):
        return self.annotate(item_count=models.Count("items"))

    def with_owner(self):
        return self.select_related("user")

    def newest(self):
        return self.order_by("-created_at")

    def recently_updated(self):
        return self.order_by("-updated_at")

    def default_first(self):
        return self.order_by("-is_default", "-updated_at")


class WatchlistItemQuerySet(models.QuerySet):
    def for_watchlist(self, watchlist):
        return self.filter(watchlist=watchlist)

    def for_watchlist_id(self, watchlist_id):
        return self.filter(watchlist_id=watchlist_id)

    def for_user(self, user):
        return self.filter(watchlist__user=user)

    def for_media(self, media):
        return self.filter(media=media)

    def with_status(self, status):
        return self.filter(status=status)

    def watching(self):
        return self.filter(status="watching")

    def completed(self):
        return self.filter(status="completed")

    def plan_to_watch(self):
        return self.filter(status="plan_to_watch")

    def dropped(self):
        return self.filter(status="dropped")

    def recently_added(self):
        return self.order_by("-added_at")

    def with_media(self):
        return self.select_related("media", "watchlist", "watchlist__user")


class WatchlistManager(models.Manager.from_queryset(WatchlistQuerySet)):
    def get_default_for(self, user):
        existing = self.filter(user=user, is_default=True).first()
        if existing:
            return existing
        name = "My Watchlist"
        if self.filter(user=user, name=name).exists():
            base = name
            i = 2
            while self.filter(user=user, name=f"{base} {i}").exists():
                i += 1
            name = f"{base} {i}"
        wl, _ = self.get_or_create(
            user=user,
            is_default=True,
            defaults={"name": name, "visibility": "private"},
        )
        return wl


class WatchlistItemManager(models.Manager.from_queryset(WatchlistItemQuerySet)):
    pass
