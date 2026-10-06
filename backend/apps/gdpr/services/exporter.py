"""Build the export archive and upload it.

The archive is a single JSON document rather than a zip of many files. A data
subject receives one file with one obvious structure, and ``json.dumps`` handles
the datetime/UUID encoding that would otherwise need custom serialisers
throughout the collector. It compresses well with gzip, so the stored object is
gzipped JSON.

The upload targets the ``gdpr_exports`` storage alias, whose bucket prefix is
private and which signs its URLs. Nothing here can be reached anonymously -- the
SeaweedFS filer would happily serve it, which is why that port is not published.
"""

import gzip
import json
import uuid

from django.conf import settings
from django.utils import timezone

from core.storage import get_gdpr_exports_storage

from apps.gdpr.services.collector import collect_user_data


def build_archive(user) -> bytes:
    """Return the gzipped JSON export for ``user``."""
    payload = collect_user_data(user)
    envelope = {
        "generated_at": timezone.now().isoformat(),
        "schema_version": 1,
        "data": payload,
    }
    raw = json.dumps(envelope, indent=2, sort_keys=True, default=str).encode()
    return gzip.compress(raw, compresslevel=9)


def store_export(user, export_request) -> tuple[str, int]:
    """Build and upload. Returns ``(storage_key, size_bytes)``."""
    body = build_archive(user)
    storage = get_gdpr_exports_storage()
    key = f"{user.pk}/{export_request.pk}/{uuid.uuid4().hex}.json.gz"
    storage.save(key, _as_file(body), max_length=len(body) + 1024)
    return key, len(body)


def _as_file(body: bytes):
    from django.core.files.base import ContentFile

    return ContentFile(body)


def presigned_download_url(storage_key: str, expires_in: int) -> str:
    import boto3
    from botocore.config import Config

    storage = get_gdpr_exports_storage()
    client = boto3.client(
        "s3",
        endpoint_url=settings.SEAWEEDFS_PUBLIC_URL,
        region_name=storage.region_name,
        aws_access_key_id=settings.AWS_ACCESS_KEY_ID,
        aws_secret_access_key=settings.AWS_SECRET_ACCESS_KEY,
        config=Config(signature_version="s3v4", s3={"addressing_style": "path"}),
    )
    return client.generate_presigned_url(
        "get_object",
        Params={
            "Bucket": storage.bucket_name,
            "Key": storage._normalize_name(storage_key),
        },
        ExpiresIn=expires_in,
    )


def delete_export_object(storage_key: str) -> None:
    if not storage_key:
        return
    try:
        get_gdpr_exports_storage().delete(storage_key)
    except Exception:  # noqa: BLE001
        pass
