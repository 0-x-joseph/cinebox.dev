import logging
from datetime import timedelta

from celery import shared_task
from django.conf import settings
from django.utils import timezone

from apps.notifications.models import Notification

logger = logging.getLogger(__name__)
BATCH_SIZE = 1000
MAX_BATCHES = 10


@shared_task
def purge_read_notifications():
    cutoff = timezone.now() - timedelta(days=settings.NOTIFICATION_READ_RETENTION_DAYS)
    deleted = 0
    for _ in range(MAX_BATCHES):
        ids = list(
            Notification.objects.filter(read=True, timestamp__lt=cutoff)
            .order_by("timestamp", "pk")
            .values_list("pk", flat=True)[:BATCH_SIZE]
        )
        if not ids:
            break
        count, _ = Notification.objects.filter(
            pk__in=ids, read=True, timestamp__lt=cutoff
        ).delete()
        deleted += count
    if deleted:
        logger.info(
            "Purged old read notifications", extra={"notification.purged": deleted}
        )
    return {"purged": deleted}
