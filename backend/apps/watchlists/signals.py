from django.conf import settings
from django.db import IntegrityError
from django.db.models.signals import post_save
from django.dispatch import receiver

from apps.watchlists.models import Watchlist

logger = __import__("logging").getLogger("trans")


@receiver(post_save, sender=settings.AUTH_USER_MODEL)
def create_default_watchlist(sender, instance, created, **kwargs):
    if not created:
        return
    try:
        Watchlist.objects.get_default_for(instance)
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
