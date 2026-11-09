from django.db import models

from apps.social.models import Block, Follow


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
        follows = Follow.objects.filter(
            follower=viewer, following_id=models.OuterRef("user_id")
        )
        blocks = Block.objects.filter(
            models.Q(blocker=viewer, blocked_id=models.OuterRef("user_id"))
            | models.Q(blocked=viewer, blocker_id=models.OuterRef("user_id"))
        )
        return self.filter(
            models.Q(user=viewer)
            | models.Q(visibility="public")
            | (
                models.Q(visibility="followers_only")
                & models.Q(models.Exists(follows))
                & ~models.Q(models.Exists(blocks))
            )
        )

    def owned_by(self, user):
        return self.filter(user=user)

    def exclude_user(self, user):
        return self.exclude(user=user)

    def with_items(self):
        from apps.watchlists.models import WatchlistItem

        return self.prefetch_related(
            models.Prefetch(
                "items", queryset=WatchlistItem.objects.with_media().recently_added()
            )
        )

    def with_item_count(self):
        return self.annotate(item_count=models.Count("items"))

    def with_owner(self):
        return self.select_related("user")

    def newest(self):
        return self.order_by("-created_at", "-pk")

    def recently_updated(self):
        return self.order_by("-updated_at", "-pk")

    def default_first(self):
        return self.order_by("-is_default", "-updated_at", "-pk")

    def search(self, query):
        return self.filter(
            models.Q(name__icontains=query) | models.Q(description__icontains=query)
        )

    def containing(self, media):
        from apps.watchlists.models import WatchlistItem

        return self.filter(
            models.Exists(
                WatchlistItem.objects.filter(
                    watchlist_id=models.OuterRef("pk"), media=media
                )
            )
        )

    def trending_since(self, cutoff):
        return (
            self.annotate(
                recent_additions=models.Count(
                    "items", filter=models.Q(items__added_at__gte=cutoff)
                )
            )
            .filter(recent_additions__gt=0)
            .order_by("-recent_additions", "-pk")
        )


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
        return self.order_by("-added_at", "-pk")

    def search(self, query):
        return self.filter(media__title__icontains=query)

    def status_counts(self):
        return self.order_by().values("status").annotate(count=models.Count("pk"))

    def statistics(self):
        counts = dict.fromkeys(self.model.Status.values, 0)
        counts.update({row["status"]: row["count"] for row in self.status_counts()})
        return {**counts, "total": sum(counts.values())}

    def with_media(self):
        return self.select_related("media", "watchlist", "watchlist__user")
