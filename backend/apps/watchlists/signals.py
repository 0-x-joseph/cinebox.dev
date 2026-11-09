import logging

from django.conf import settings
from django.db import IntegrityError
from django.db.models.signals import post_delete, post_save, pre_save
from django.dispatch import receiver

from apps.watchlists.models import Watchlist, WatchlistItem
from apps.watchlists.services import WatchlistService

logger = logging.getLogger("trans")


@receiver(post_save, sender=settings.AUTH_USER_MODEL)
def create_default_watchlist(sender, instance, created, raw=False, **kwargs):
    if not created or raw:
        return
    try:
        WatchlistService.get_default_watchlist(instance)
    except IntegrityError:
        logger.warning(
            "Default watchlist already exists (race condition)",
            extra={"user.id": str(instance.id)},
        )
    except Exception:
        logger.error(
            "Error creating default watchlist",
            exc_info=True,
            extra={"user.id": str(instance.id)},
        )


@receiver(pre_save, sender=WatchlistItem)
def remember_watchlist(sender, instance, raw=False, update_fields=None, **kwargs):
    instance._previous_watchlist_id = None
    membership_change = not update_fields or {"watchlist", "watchlist_id"}.intersection(
        update_fields
    )
    if not raw and instance.pk and membership_change:
        instance._previous_watchlist_id = (
            sender.objects.filter(pk=instance.pk)
            .values_list("watchlist_id", flat=True)
            .first()
        )


@receiver(post_save, sender=Watchlist)
@receiver(post_delete, sender=Watchlist)
def watchlist_changed(sender, instance, raw=False, **kwargs):
    if not raw:
        WatchlistService.invalidate((instance.pk,))


@receiver(post_save, sender=WatchlistItem)
@receiver(post_delete, sender=WatchlistItem)
def item_changed(sender, instance, signal, raw=False, update_fields=None, **kwargs):
    if not raw:
        ids = {instance.watchlist_id, getattr(instance, "_previous_watchlist_id", None)}
        discovery = (
            signal is post_delete
            or not update_fields
            or bool(
                {"watchlist", "watchlist_id", "added_at"}.intersection(update_fields)
            )
        )
        WatchlistService.invalidate(
            (pk for pk in ids if pk is not None), discovery=discovery
        )
