import logging
from datetime import timedelta
from functools import partial

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.mail import send_mail
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import NotFound

from apps.activity.choices import EventType
from apps.activity.services import log
from apps.gdpr.exceptions import (
    ExportEmailMissing,
    ExportExpired,
    ExportFailed,
    ExportPending,
    ExportUnavailable,
)
from apps.gdpr.models import ExportRequest
from apps.gdpr.services.exporter import ExportStorageService

logger = logging.getLogger("trans")
User = get_user_model()


class ExportService:
    @classmethod
    def list_for_user(cls, user):
        return ExportRequest.objects.filter(user=user)

    @classmethod
    def get_owned(cls, user, export_id):
        export = cls.list_for_user(user).filter(pk=export_id).first()
        if export is None:
            raise NotFound("Not found.")
        return export

    @classmethod
    def request_export(cls, user, *, activity_logger=None):
        with transaction.atomic():
            User.objects.select_for_update().get(pk=user.pk)
            now = timezone.now()
            pending = (
                cls.list_for_user(user)
                .filter(status=ExportRequest.Status.PENDING, expires_at__gt=now)
                .first()
            )
            if pending is not None:
                return pending
            export = ExportRequest.objects.create(
                user=user,
                expires_at=now + timedelta(hours=settings.GDPR_EXPORT_TTL_HOURS),
            )
            cls._audit(user, EventType.EXPORT_REQUESTED, export.pk, activity_logger)
            transaction.on_commit(partial(cls._queue_build, export.pk))
        return export

    @classmethod
    def _queue_build(cls, export_id):
        from apps.gdpr.tasks import build_export

        try:
            build_export.delay(str(export_id))
        except Exception as exc:
            logger.error(
                "GDPR build could not be queued",
                extra={"export.id": str(export_id), "error.type": type(exc).__name__},
            )
            cls.fail_build(export_id, "The export could not be queued.")
            raise ExportUnavailable() from exc

    @classmethod
    def ensure_ready(cls, export):
        if export.status == ExportRequest.Status.FAILED:
            raise ExportFailed()
        if export.status != ExportRequest.Status.READY:
            raise ExportPending()
        if export.is_expired:
            raise ExportExpired()

    @classmethod
    def open_download(cls, user, export_id, *, activity_logger=None):
        export = cls.get_owned(user, export_id)
        cls.ensure_ready(export)
        handle = ExportStorageService.open(export.storage_key)
        try:
            cls._audit(user, EventType.EXPORT_DOWNLOADED, export.pk, activity_logger)
        except Exception:
            handle.close()
            raise
        return export, handle

    @classmethod
    def request_link(cls, user, export_id, *, activity_logger=None):
        with transaction.atomic():
            export = cls.get_owned(user, export_id)
            cls.ensure_ready(export)
            if not user.email:
                raise ExportEmailMissing()
            ttl = cls.link_ttl(export, settings.GDPR_PRESIGNED_URL_TTL)
            cls._audit(
                user, EventType.EXPORT_LINK_REQUESTED, export.pk, activity_logger
            )
            transaction.on_commit(partial(cls._queue_link, export.pk, ttl))
        return ttl

    @classmethod
    def _queue_link(cls, export_id, ttl):
        from apps.gdpr.tasks import send_export_link_email

        try:
            send_export_link_email.delay(str(export_id), ttl)
        except Exception as exc:
            logger.error(
                "GDPR link email could not be queued",
                extra={"export.id": str(export_id), "error.type": type(exc).__name__},
            )
            cls.link_failed(export_id)
            raise ExportUnavailable() from exc

    @classmethod
    def link_ttl(cls, export, requested_ttl):
        remaining = int((export.expires_at - timezone.now()).total_seconds())
        if remaining < 1:
            raise ExportExpired()
        if requested_ttl < 1:
            raise ExportUnavailable()
        return min(requested_ttl, remaining)

    @classmethod
    def build(cls, export_id):
        export = (
            ExportRequest.objects.select_related("user").filter(pk=export_id).first()
        )
        if export is None:
            return {"status": "missing"}
        if export.status == ExportRequest.Status.READY:
            return {"status": "already_ready"}
        if export.is_expired:
            cls.fail_build(
                export_id, "Expired before the export could be built.", audit=False
            )
            return {"status": "expired"}
        if export.status == ExportRequest.Status.FAILED:
            return {"status": "failed"}

        key, size = ExportStorageService.store(export.user, export)
        try:
            with transaction.atomic():
                current = (
                    ExportRequest.objects.select_for_update()
                    .filter(pk=export_id)
                    .first()
                )
                if current is None:
                    result = {"status": "missing"}
                elif current.status == ExportRequest.Status.READY:
                    result = {"status": "already_ready"}
                elif current.status == ExportRequest.Status.FAILED:
                    result = {"status": "failed"}
                elif current.is_expired:
                    current.mark_failed("Expired before the export could be built.")
                    result = {"status": "expired"}
                else:
                    current.mark_ready(key, size)
                    result = {"status": "ready", "size": size}
        except Exception:
            ExportStorageService.discard(key)
            raise
        if result["status"] != "ready":
            ExportStorageService.discard(key)
        return result

    @classmethod
    def fail_build(
        cls, export_id, message="The export could not be generated.", *, audit=True
    ):
        with transaction.atomic():
            export = (
                ExportRequest.objects.select_for_update()
                .filter(pk=export_id, status=ExportRequest.Status.PENDING)
                .first()
            )
            if export is None:
                return
            export.mark_failed(message)
            if audit:
                cls._audit(export.user, EventType.EXPORT_BUILD_FAILED, export.pk)

    @classmethod
    def send_link(cls, export_id, requested_ttl):
        export = (
            ExportRequest.objects.select_related("user").filter(pk=export_id).first()
        )
        if export is None:
            return {"status": "missing"}
        if export.status != ExportRequest.Status.READY or export.is_expired:
            return {"status": "skipped"}
        if not export.user.email:
            return {"status": "no_email"}
        try:
            ttl = cls.link_ttl(export, requested_ttl)
        except ExportExpired:
            return {"status": "skipped"}
        url = ExportStorageService.presigned_url(export.storage_key, ttl)
        body = (
            f"Hello {export.user.username},\n\n"
            f"Your personal data export is ready to download:\n\n{url}\n\n"
            f"This link expires in {ttl} seconds. "
            "It grants full access to your personal data -- "
            "do not forward it to anyone.\n\n"
            "If you did not request this, you can ignore this email; "
            "the link expires on its own."
        )
        sent = send_mail(
            "Your personal data export is ready",
            body,
            settings.DEFAULT_FROM_EMAIL,
            [export.user.email],
            fail_silently=False,
        )
        if sent != 1:
            raise ExportUnavailable("The export email could not be sent.")
        cls._audit(export.user, EventType.EXPORT_LINK_EMAILED, export.pk)
        cls._queue_link_notification(export.user_id, export.pk)
        return {"status": "sent"}

    @classmethod
    def _queue_link_notification(cls, user_id, export_id):
        from apps.notifications.tasks import notify_export_link_emailed

        try:
            notify_export_link_emailed.delay(str(user_id), str(export_id))
        except Exception as exc:
            logger.error(
                "Export email notification could not be queued",
                extra={
                    "export.id": str(export_id),
                    "user.id": str(user_id),
                    "error.type": type(exc).__name__,
                },
            )

    @classmethod
    def link_failed(cls, export_id):
        export = (
            ExportRequest.objects.select_related("user").filter(pk=export_id).first()
        )
        if export is not None:
            cls._audit(export.user, EventType.EXPORT_LINK_FAILED, export.pk)

    @classmethod
    def revoke(cls, user, export_id, *, activity_logger=None):
        with transaction.atomic():
            export = (
                cls.list_for_user(user).select_for_update().filter(pk=export_id).first()
            )
            if export is None:
                raise NotFound("Not found.")
            ExportStorageService.delete(export.storage_key)
            export.delete()
            cls._audit(user, EventType.EXPORT_REVOKED, export_id, activity_logger)

    @classmethod
    def purge_expired(cls, *, batch_size=100):
        exports = ExportRequest.objects.filter(expires_at__lte=timezone.now())
        return cls._purge(exports, batch_size=batch_size)

    @classmethod
    def purge_for_user(cls, user_id):
        return cls._purge(ExportRequest.objects.filter(user_id=user_id))

    @classmethod
    def _purge(cls, exports, *, batch_size=None):
        ids = exports.values_list("pk", flat=True)
        if batch_size is not None:
            ids = ids[:batch_size]
        deleted = 0
        for export_id in list(ids):
            try:
                with transaction.atomic():
                    export = exports.select_for_update().filter(pk=export_id).first()
                    if export is not None:
                        ExportStorageService.delete(export.storage_key)
                        export.delete()
                        deleted += 1
            except ExportUnavailable:
                continue
        return deleted

    @classmethod
    def _audit(cls, user, event_type, export_id, activity_logger=None):
        if activity_logger is None:
            activity_logger = partial(log, user)
        activity_logger(event_type, {"export.id": str(export_id)})
