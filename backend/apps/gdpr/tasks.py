import logging

from celery import shared_task

from apps.gdpr.services.exporter import ExportStorageService
from apps.gdpr.services.exports import ExportService

logger = logging.getLogger("trans")
MAX_ATTEMPTS = 3
BATCH_SIZE = 100
BUILD_EXPORT_TIME_LIMIT = 900
BUILD_EXPORT_SOFT_TIME_LIMIT = 840


@shared_task(
    bind=True,
    max_retries=MAX_ATTEMPTS,
    time_limit=BUILD_EXPORT_TIME_LIMIT,
    soft_time_limit=BUILD_EXPORT_SOFT_TIME_LIMIT,
)
def build_export(self, export_request_id):
    try:
        return ExportService.build(export_request_id)
    except Exception as exc:
        logger.error(
            "GDPR export build failed",
            extra={
                "export.id": str(export_request_id),
                "error.type": type(exc).__name__,
                "task.retries": self.request.retries,
            },
        )
        if self.request.retries >= self.max_retries:
            ExportService.fail_build(export_request_id)
            return {"status": "failed"}
        raise self.retry(exc=exc, countdown=30 * (2**self.request.retries))


@shared_task(bind=True, max_retries=MAX_ATTEMPTS)
def send_export_link_email(self, export_request_id, ttl):
    try:
        return ExportService.send_link(export_request_id, ttl)
    except Exception as exc:
        logger.error(
            "GDPR export link delivery failed",
            extra={
                "export.id": str(export_request_id),
                "error.type": type(exc).__name__,
                "task.retries": self.request.retries,
            },
        )
        if self.request.retries >= self.max_retries:
            ExportService.link_failed(export_request_id)
            return {"status": "failed"}
        raise self.retry(exc=exc, countdown=30 * (2**self.request.retries))


@shared_task(bind=True, max_retries=MAX_ATTEMPTS)
def delete_export_object(self, storage_key):
    try:
        ExportStorageService.delete(storage_key)
    except Exception as exc:
        raise self.retry(exc=exc, countdown=30 * (2**self.request.retries))


@shared_task
def purge_expired_exports():
    deleted = ExportService.purge_expired(batch_size=BATCH_SIZE)
    if deleted:
        logger.info("Purged expired GDPR exports", extra={"export.purged": deleted})
    return {"purged": deleted}


@shared_task
def purge_expired_exports_for_user(user_id):
    return {"removed": ExportService.purge_for_user(user_id)}
