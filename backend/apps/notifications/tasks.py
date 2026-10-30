import logging

from celery import shared_task
from django.conf import settings

from apps.notifications.services import NotificationService

logger = logging.getLogger(__name__)
BATCH_SIZE = 1000
MAX_BATCHES = 10


@shared_task
def purge_read_notifications():
    deleted = NotificationService.purge_read(
        retention_days=settings.NOTIFICATION_READ_RETENTION_DAYS,
        batch_size=BATCH_SIZE,
        max_batches=MAX_BATCHES,
    )
    if deleted:
        logger.info(
            "Purged old read notifications", extra={"notification.purged": deleted}
        )
    return {"purged": deleted}
