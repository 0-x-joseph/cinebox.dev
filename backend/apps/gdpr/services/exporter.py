import gzip
import json
import logging
import uuid
from contextlib import closing

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError
from django.conf import settings
from django.core.files.base import ContentFile
from django.utils import timezone

from apps.gdpr.exceptions import ExportFileMissing, ExportUnavailable
from apps.gdpr.models import ExportRequest
from apps.gdpr.services.collector import ExportCollectorService
from core.storage import get_gdpr_exports_storage

logger = logging.getLogger("trans")


class ExportStorageService:
    @classmethod
    def build_archive(cls, user):
        envelope = {
            "generated_at": timezone.now().isoformat(),
            "schema_version": 1,
            "data": ExportCollectorService.collect(user),
        }
        raw = json.dumps(envelope, indent=2, sort_keys=True, default=str).encode()
        return gzip.compress(raw, compresslevel=9)

    @classmethod
    def store(cls, user, export_request):
        body = cls.build_archive(user)
        name = f"{user.pk.hex[:16]}/{export_request.pk}/{uuid.uuid4().hex}.json.gz"
        max_length = ExportRequest._meta.get_field("storage_key").max_length
        key = get_gdpr_exports_storage().save(
            name, ContentFile(body), max_length=max_length
        )
        return key, len(body)

    @classmethod
    def open(cls, storage_key):
        if not storage_key:
            raise ExportFileMissing()
        try:
            return get_gdpr_exports_storage().open(storage_key, "rb")
        except FileNotFoundError as exc:
            raise ExportFileMissing() from exc
        except (OSError, BotoCoreError, ClientError) as exc:
            cls._storage_failure("open", exc)

    @classmethod
    def presigned_url(cls, storage_key, expires_in):
        storage = get_gdpr_exports_storage()
        try:
            with closing(
                boto3.client(
                    "s3",
                    endpoint_url=settings.SEAWEEDFS_PUBLIC_URL,
                    region_name=storage.region_name,
                    aws_access_key_id=settings.AWS_ACCESS_KEY_ID,
                    aws_secret_access_key=settings.AWS_SECRET_ACCESS_KEY,
                    config=Config(
                        signature_version="s3v4", s3={"addressing_style": "path"}
                    ),
                )
            ) as client:
                return client.generate_presigned_url(
                    "get_object",
                    Params={
                        "Bucket": storage.bucket_name,
                        "Key": storage._normalize_name(storage_key),
                    },
                    ExpiresIn=expires_in,
                )
        except (BotoCoreError, ClientError) as exc:
            cls._storage_failure("sign", exc)

    @classmethod
    def delete(cls, storage_key):
        if not storage_key:
            return
        try:
            get_gdpr_exports_storage().delete(storage_key)
        except FileNotFoundError:
            return
        except (OSError, BotoCoreError, ClientError) as exc:
            cls._storage_failure("delete", exc)

    @classmethod
    def discard(cls, storage_key):
        from apps.gdpr.tasks import delete_export_object

        try:
            cls.delete(storage_key)
        except ExportUnavailable:
            try:
                delete_export_object.delay(storage_key)
            except Exception as exc:
                logger.error(
                    "GDPR archive cleanup could not be queued",
                    extra={
                        "export.storage_key": storage_key,
                        "error.type": type(exc).__name__,
                    },
                )

    @classmethod
    def _storage_failure(cls, operation, error):
        logger.error(
            "GDPR storage operation failed",
            extra={"export.operation": operation, "error.type": type(error).__name__},
        )
        raise ExportUnavailable() from error
