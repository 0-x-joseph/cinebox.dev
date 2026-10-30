import logging

from celery import shared_task
from django.conf import settings

from apps.notifications.services import NotificationService

logger = logging.getLogger(__name__)
BATCH_SIZE = 1000
MAX_BATCHES = 10
MAX_ATTEMPTS = 3


@shared_task(bind=True, max_retries=MAX_ATTEMPTS)
def notify_export_link_emailed(self, recipient_id, export_id):
    try:
        notification = NotificationService.notify_export_link_emailed(
            recipient_id, export_id
        )
    except Exception as exc:
        logger.error(
            "Export email notification failed",
            extra={
                "export.id": str(export_id),
                "user.id": str(recipient_id),
                "error.type": type(exc).__name__,
                "task.retries": self.request.retries,
            },
        )
        if self.request.retries >= self.max_retries:
            return {"status": "failed"}
        raise self.retry(exc=exc, countdown=30 * (2**self.request.retries))
    return {"status": "notified" if notification is not None else "skipped"}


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
