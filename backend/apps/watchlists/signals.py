from django.db.models.signals import post_save
from django.dispatch import receiver
from django.conf import settings
from apps.watchlists.models import Watchlist
from django.db import IntegrityError

logger = __import__('logging').getLogger('trans')


@receiver(post_save, sender=settings.AUTH_USER_MODEL)
def create_default_watchlist(sender, instance, created, **kwargs):
    if not created:
        return
    try:
        Watchlist.objects.get_default_for(instance)
    except IntegrityError:
        logger.warning(
            f"Failed to create default watchlist for user {instance.id} - race condition"
        )
    except Exception as e:
        logger.error(
            f"Error creating default watchlist for user {instance.id}: {e}"
        )
