import logging

from celery import shared_task
from django.conf import settings
from django.core.mail import send_mail
from django.utils import timezone

from apps.activity.choices import EventType
from apps.activity.services import log
from apps.gdpr.models import ExportRequest
from apps.gdpr.services.exporter import (
    delete_export_object,
    presigned_download_url,
    store_export,
)

logger = logging.getLogger(__name__)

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
    """Collect one user's data, upload it, and mark the request ready."""
    try:
        export_request = ExportRequest.objects.select_related("user").get(
            pk=export_request_id
        )
    except ExportRequest.DoesNotExist:
        logger.warning(
            "Export request vanished before build",
            extra={"export.id": str(export_request_id)},
        )
        return {"status": "missing"}

    if export_request.status == ExportRequest.Status.READY:
        return {"status": "already_ready"}

    if export_request.is_expired:
        export_request.mark_failed("Expired before the export could be built.")
        return {"status": "expired"}

    try:
        key, size = store_export(export_request.user, export_request)
    except Exception as exc:
        logger.error(
            "Failed to build GDPR export",
            exc_info=True,
            extra={
                "export.id": str(export_request.pk),
                "user.id": str(export_request.user_id),
                "task.name": "apps.gdpr.tasks.build_export",
                "task.retries": self.request.retries,
            },
        )
        if self.request.retries >= self.max_retries:
            export_request.mark_failed(str(exc))
            log(
                export_request.user,
                EventType.EXPORT_BUILD_FAILED,
                {"export.id": str(export_request.pk)},
            )
            return {"status": "failed"}
        raise self.retry(exc=exc, countdown=30 * (2**self.request.retries))

    export_request.mark_ready(key, size)
    logger.info(
        "GDPR export ready",
        extra={
            "export.id": str(export_request.pk),
            "user.id": str(export_request.user_id),
            "export.size_bytes": size,
            "export.expires_at": export_request.expires_at.isoformat(),
        },
    )
    return {"status": "ready", "size": size}


@shared_task(bind=True, max_retries=MAX_ATTEMPTS)
def send_export_link_email(self, export_request_id, ttl):
    try:
        export_request = ExportRequest.objects.select_related("user").get(
            pk=export_request_id
        )
    except ExportRequest.DoesNotExist:
        logger.warning(
            "Export request vanished before link email",
            extra={"export.id": str(export_request_id)},
        )
        return {"status": "missing"}

    if export_request.status != ExportRequest.Status.READY or export_request.is_expired:
        logger.info(
            "Export no longer downloadable, link email skipped",
            extra={
                "export.id": str(export_request.pk),
                "export.status": export_request.status,
            },
        )
        return {"status": "skipped"}

    address = export_request.user.email
    if not address:
        logger.warning(
            "Export link email skipped: account has no email address",
            extra={
                "export.id": str(export_request.pk),
                "user.id": str(export_request.user_id),
            },
        )
        return {"status": "no_email"}

    url = presigned_download_url(export_request.storage_key, ttl)
    subject = "Your personal data export is ready"
    body = (
        f"Hello {export_request.user.username},\n\n"
        f"Your personal data export is ready to download:\n\n{url}\n\n"
        f"This link expires in {ttl // 60} minutes. "
        "It grants full access to your personal data -- "
        "do not forward it to anyone.\n\n"
        "If you did not request this, you can ignore this email; "
        "the link expires on its own."
    )
    try:
        send_mail(
            subject,
            body,
            settings.DEFAULT_FROM_EMAIL,
            [address],
            fail_silently=False,
        )
    except Exception as exc:
        logger.error(
            "Failed to send GDPR export link email",
            exc_info=True,
            extra={
                "export.id": str(export_request.pk),
                "user.id": str(export_request.user_id),
                "task.name": "apps.gdpr.tasks.send_export_link_email",
                "task.retries": self.request.retries,
            },
        )
        if self.request.retries >= self.max_retries:
            log(
                export_request.user,
                EventType.EXPORT_LINK_FAILED,
                {"export.id": str(export_request.pk)},
            )
            return {"status": "failed"}
        raise self.retry(exc=exc, countdown=30 * (2**self.request.retries))

    log(
        export_request.user,
        EventType.EXPORT_LINK_EMAILED,
        {"export.id": str(export_request.pk)},
    )
    logger.info(
        "GDPR export link emailed",
        extra={
            "export.id": str(export_request.pk),
            "user.id": str(export_request.user_id),
            "export.presigned_ttl": ttl,
        },
    )
    return {"status": "sent"}


@shared_task
def purge_expired_exports():
    now = timezone.now()
    expired = ExportRequest.objects.filter(expires_at__lte=now).only(
        "id", "storage_key"
    )[:BATCH_SIZE]

    deleted = 0
    for export_request in expired:
        if (
            export_request.status == ExportRequest.Status.READY
            and export_request.storage_key
        ):
            delete_export_object(export_request.storage_key)
        export_request.delete()
        deleted += 1

    if deleted:
        logger.info(
            "Purged expired GDPR exports",
            extra={"export.purged": deleted},
        )
    return {"purged": deleted}


@shared_task
def purge_expired_exports_for_user(user_id):
    requests = ExportRequest.objects.filter(user_id=user_id).only("id", "storage_key")
    removed = 0
    for export_request in requests:
        delete_export_object(export_request.storage_key)
        export_request.delete()
        removed += 1
    return {"removed": removed}
