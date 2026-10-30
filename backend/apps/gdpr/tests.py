import gzip
import json
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stderr
from datetime import timedelta
from io import BytesIO, StringIO
from unittest.mock import Mock, patch

from allauth.account.models import EmailAddress
from allauth.socialaccount.models import SocialAccount
from botocore.exceptions import ClientError, EndpointConnectionError
from celery.exceptions import Retry
from django.contrib.auth import get_user_model
from django.contrib.contenttypes.models import ContentType
from django.core.cache import cache
from django.db import connection, connections, transaction
from django.test import SimpleTestCase, override_settings, skipUnlessDBFeature
from django.urls import include, path, reverse
from django.utils import timezone
from drf_spectacular.generators import SchemaGenerator
from drf_spectacular.validation import validate_schema
from rest_framework import status
from rest_framework.test import APIClient, APITestCase, APITransactionTestCase
from rest_framework_simplejwt.tokens import AccessToken

from apps.activity.choices import EventType
from apps.activity.models import Activity
from apps.chat.models import Conversation, ConversationParticipant, Message
from apps.gdpr.exceptions import ExportUnavailable
from apps.gdpr.models import ExportRequest
from apps.gdpr.services.collector import ExportCollectorService
from apps.gdpr.services.exporter import ExportStorageService
from apps.gdpr.services.exports import ExportService
from apps.gdpr.tasks import (
    build_export,
    delete_export_object,
    purge_expired_exports,
    purge_expired_exports_for_user,
    send_export_link_email,
)
from apps.media.models import Media
from apps.notifications.models import Notification
from apps.notifications.services import NotificationService
from apps.notifications.tasks import notify_export_link_emailed
from apps.posts.models import Post
from apps.reactions.models import PostVote, Reaction
from apps.social.models import Block, Follow
from apps.watchlists.models import Watchlist, WatchlistItem

User = get_user_model()

CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}


class FakeExportStorage:
    """In-memory stand-in for the private gdpr_exports storage."""

    def __init__(self):
        self.objects = {}
        self.deleted = []
        self.presigned_calls = []

    def save(self, name, content, max_length=None):
        data = content.read() if hasattr(content, "read") else bytes(content)
        self.objects[name] = data
        return name

    def open(self, name, mode="rb"):
        import io

        if name not in self.objects:
            raise FileNotFoundError(name)
        return io.BytesIO(self.objects[name])

    def delete(self, name):
        self.deleted.append(name)
        self.objects.pop(name, None)

    def url(self, name, expire=None):
        # Deliberately mirrors django-storages: a custom_domain short-circuits
        # presigning and returns a bare URL. If the production code regressed to
        # storage.url(), this returns unsigned and the assertion fails.
        return f"https://localhost/gdpr-private-data/{name}"

    @property
    def bucket_name(self):
        return "cinebox-media"

    @property
    def region_name(self):
        return "us-east-1"

    def _normalize_name(self, name):
        return f"gdpr-private-data/{name}"

    @property
    def connection(self):
        """A real boto3 client so presigned_download_url() is exercised for real.

        The signing is the part that broke, so it is not faked. The URL is
        generated without a network call.
        """
        import boto3
        from botocore.config import Config

        return _FakeConnection(
            boto3.client(
                "s3",
                endpoint_url="http://localhost:8333",
                region_name="us-east-1",
                aws_access_key_id="cinebox",
                aws_secret_access_key="change-me",
                config=Config(
                    signature_version="s3v4", s3={"addressing_style": "path"}
                ),
            )
        )


class _FakeConnection:
    """Wraps a real boto3 client to mimic ``storage.connection``."""

    def __init__(self, client):
        self.meta = _FakeMeta(client)


class _FakeMeta:
    def __init__(self, client):
        self.client = client


@override_settings(CACHES=CACHES)
class ExportCollectionTests(APITestCase):
    def setUp(self):
        self.storage = FakeExportStorage()
        self.client = APIClient()
        self.url = reverse("gdpr-export-collection")
        self.user = self._make_user("exporter")
        self._login(self.user)
        for target in ("apps.gdpr.services.exporter.get_gdpr_exports_storage",):
            p = patch(target, return_value=self.storage)
            p.start()
            self.addCleanup(p.stop)
        cache.clear()

    def _make_user(self, username, email=None):
        user = User.objects.create_user(
            username=username, email=email or f"{username}@example.com", password="p"
        )
        EmailAddress.objects.create(
            user=user, email=user.email, verified=True, primary=True
        )
        return user

    def _login(self, user):
        from rest_framework_simplejwt.tokens import AccessToken

        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(user)}"
        )

    def _ready_export(self, user=None, payload=None):
        """An export row plus its stored object, ready to download."""
        user = user or self.user
        request = ExportRequest.objects.create(
            user=user, expires_at=timezone.now() + timedelta(hours=1)
        )
        key, size = ExportStorageService.store(user, request)
        request.mark_ready(key, size)
        return request

    # --- requesting -----------------------------------------------------

    def test_post_creates_a_pending_export_and_queues_the_task(self):
        with (
            patch("apps.gdpr.tasks.build_export.delay") as delay,
            self.captureOnCommitCallbacks(execute=True),
        ):
            response = self.client.post(self.url, {}, format="json")
        self.assertEqual(response.status_code, status.HTTP_202_ACCEPTED, response.data)
        self.assertEqual(response.data["status"], ExportRequest.Status.PENDING)
        self.assertEqual(ExportRequest.objects.filter(user=self.user).count(), 1)
        delay.assert_called_once()

    def test_second_request_while_pending_does_not_queue_a_duplicate(self):
        with patch("apps.gdpr.tasks.build_export.delay") as delay:
            with self.captureOnCommitCallbacks(execute=True):
                self.client.post(self.url, {}, format="json")
            with self.captureOnCommitCallbacks(execute=True):
                self.client.post(self.url, {}, format="json")
        self.assertEqual(ExportRequest.objects.filter(user=self.user).count(), 1)
        delay.assert_called_once()

    def test_requires_authentication(self):
        self.client.credentials()
        self.assertEqual(
            self.client.post(self.url, {}, format="json").status_code,
            status.HTTP_401_UNAUTHORIZED,
        )

    def test_list_returns_only_the_callers_exports(self):
        self._ready_export()
        other = self._make_user("intruder", email="i@example.com")
        self._ready_export(user=other)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 1)
        self.assertEqual(
            response.data[0]["id"],
            str(ExportRequest.objects.filter(user=self.user).first().pk),
        )

    def test_serialized_export_never_exposes_the_storage_key(self):
        export = self._ready_export()
        self.assertTrue(export.storage_key)
        body = str(self.client.get(self.url).data)
        self.assertNotIn(export.storage_key, body)
        self.assertNotIn("storage_key", body)

    # --- downloading ----------------------------------------------------

    def test_download_streams_the_archive(self):
        export = self._ready_export()
        response = self.client.get(reverse("gdpr-export-download", args=[export.pk]))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("attachment", response["Content-Disposition"])
        body = b"".join(response.streaming_content)
        payload = json.loads(gzip.decompress(body))
        self.assertEqual(payload["data"]["profile"]["username"], self.user.username)

    def test_download_is_not_cacheable(self):
        export = self._ready_export()
        response = self.client.get(reverse("gdpr-export-download", args=[export.pk]))
        self.assertEqual(response["Cache-Control"], "no-store")

    def test_download_while_pending_is_accepted_not_served(self):
        export = ExportRequest.objects.create(
            user=self.user, expires_at=timezone.now() + timedelta(hours=1)
        )
        response = self.client.get(reverse("gdpr-export-download", args=[export.pk]))
        self.assertEqual(response.status_code, status.HTTP_202_ACCEPTED)

    def test_download_after_failure_is_a_conflict(self):
        export = ExportRequest.objects.create(
            user=self.user, expires_at=timezone.now() + timedelta(hours=1)
        )
        export.mark_failed("boom")
        response = self.client.get(reverse("gdpr-export-download", args=[export.pk]))
        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
        # The internal reason is not echoed back.
        self.assertNotIn("boom", str(response.data))

    def test_expired_export_download_is_gone(self):
        export = self._ready_export()
        ExportRequest.objects.filter(pk=export.pk).update(
            expires_at=timezone.now() - timedelta(minutes=1)
        )
        response = self.client.get(reverse("gdpr-export-download", args=[export.pk]))
        self.assertEqual(response.status_code, status.HTTP_410_GONE)

    def test_missing_object_is_reported_as_gone(self):
        export = self._ready_export()
        self.storage.objects.pop(export.storage_key, None)
        response = self.client.get(reverse("gdpr-export-download", args=[export.pk]))
        self.assertEqual(response.status_code, status.HTTP_410_GONE)

    def test_download_requires_authentication(self):
        export = self._ready_export()
        self.client.credentials()
        response = self.client.get(reverse("gdpr-export-download", args=[export.pk]))
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    # --- ownership: the point of the feature ---------------------------

    def test_cannot_read_another_users_export(self):
        theirs = self._ready_export(user=self._make_user("victim", email="v@e.com"))
        response = self.client.get(reverse("gdpr-export-download", args=[theirs.pk]))
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_cannot_read_another_users_export_status(self):
        theirs = self._ready_export(user=self._make_user("victim2", email="v2@e.com"))
        response = self.client.get(reverse("gdpr-export-detail", args=[theirs.pk]))
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_cannot_revoke_another_users_export(self):
        theirs = self._ready_export(user=self._make_user("victim3", email="v3@e.com"))
        response = self.client.delete(reverse("gdpr-export-revoke", args=[theirs.pk]))
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
        self.assertTrue(ExportRequest.objects.filter(pk=theirs.pk).exists())

    def test_cannot_get_a_link_for_another_users_export(self):
        theirs = self._ready_export(user=self._make_user("victim4", email="v4@e.com"))
        response = self.client.post(
            reverse("gdpr-export-link", args=[theirs.pk]), {}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    # --- presigned link -------------------------------------------------

    def test_presigned_link_is_actually_signed(self):
        """The bug this guards: storage.url() returns an unsigned URL when
        custom_domain is set, which would expose the private prefix."""
        export = self._ready_export()
        url = ExportStorageService.presigned_url(export.storage_key, 3600)
        # The fake storage's url() is unsigned, so a signature here can only
        # come from the explicit boto3 signing path.
        self.assertIn("X-Amz-Signature", url)
        self.assertNotEqual(url, self.storage.url(export.storage_key))

    def test_presigned_link_is_signed_for_the_browser_reachable_host(self):
        """SigV4 signs the `host` header, so the signed host must be what the
        browser actually sends. Signing against the internal `seaweedfs` endpoint
        produced URLs that failed with SignatureDoesNotMatch the moment the host
        was rewritten to something reachable -- the exact error this guards."""
        from urllib.parse import urlparse

        from django.conf import settings

        export = self._ready_export()
        url = ExportStorageService.presigned_url(export.storage_key, 3600)
        self.assertEqual(
            urlparse(url).netloc, urlparse(settings.SEAWEEDFS_PUBLIC_URL).netloc
        )
        self.assertNotIn("seaweedfs", urlparse(url).netloc)

    def test_presigned_link_is_not_served_for_an_expired_export(self):
        export = self._ready_export()
        ExportRequest.objects.filter(pk=export.pk).update(
            expires_at=timezone.now() - timedelta(minutes=1)
        )
        response = self.client.post(
            reverse("gdpr-export-link", args=[export.pk]), {}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_410_GONE)

    def test_link_endpoint_queues_email_and_reveals_no_url(self):
        """The URL must never appear in a response: it is generated inside the
        delivery task and sent to the account email address instead."""
        export = self._ready_export()
        with (
            patch("apps.gdpr.tasks.send_export_link_email.delay") as delay,
            self.captureOnCommitCallbacks(execute=True),
        ):
            response = self.client.post(
                reverse("gdpr-export-link", args=[export.pk]), {}, format="json"
            )
        self.assertEqual(response.status_code, status.HTTP_202_ACCEPTED, response.data)
        self.assertNotIn("url", response.data)
        self.assertNotIn("warning", response.data)
        self.assertGreater(response.data["expires_in"], 0)
        self.assertLessEqual(response.data["expires_in"], 3600)
        delay.assert_called_once_with(str(export.pk), response.data["expires_in"])

    def test_link_endpoint_409_without_account_email(self):
        """No address on file means nowhere to send the link."""
        user = User.objects.create_user(username="noemail", email="", password="p")
        self._login(user)
        export = self._ready_export(user=user)
        with patch("apps.gdpr.tasks.send_export_link_email.delay") as delay:
            response = self.client.post(
                reverse("gdpr-export-link", args=[export.pk]), {}, format="json"
            )
        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
        delay.assert_not_called()

    def test_presigned_link_requires_authentication(self):
        export = self._ready_export()
        self.client.credentials()
        response = self.client.post(
            reverse("gdpr-export-link", args=[export.pk]), {}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    # --- revoke ---------------------------------------------------------

    def test_revoke_deletes_object_and_row(self):
        export = self._ready_export()
        response = self.client.delete(reverse("gdpr-export-revoke", args=[export.pk]))
        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)
        self.assertIn(export.storage_key, self.storage.deleted)
        self.assertFalse(ExportRequest.objects.filter(pk=export.pk).exists())


@override_settings(CACHES=CACHES)
class ExportTaskTests(APITestCase):
    def setUp(self):
        self.enterContext(
            patch("apps.notifications.tasks.notify_export_link_emailed.delay")
        )
        self.storage = FakeExportStorage()
        self.user = User.objects.create_user(
            username="taskuser", email="taskuser@example.com", password="p"
        )
        EmailAddress.objects.create(
            user=self.user, email=self.user.email, verified=True, primary=True
        )
        for target in ("apps.gdpr.services.exporter.get_gdpr_exports_storage",):
            p = patch(target, return_value=self.storage)
            p.start()
            self.addCleanup(p.stop)

    def test_build_export_stores_and_marks_ready(self):
        from apps.gdpr.tasks import build_export

        request = ExportRequest.objects.create(
            user=self.user, expires_at=timezone.now() + timedelta(hours=1)
        )
        result = build_export(str(request.pk))
        request.refresh_from_db()
        self.assertEqual(result["status"], "ready")
        self.assertEqual(request.status, ExportRequest.Status.READY)
        self.assertIn(request.storage_key, self.storage.objects)
        self.assertGreater(request.size_bytes, 0)
        self.assertIsNotNone(request.completed_at)

    def test_build_export_is_idempotent(self):
        from apps.gdpr.tasks import build_export

        request = ExportRequest.objects.create(
            user=self.user, expires_at=timezone.now() + timedelta(hours=1)
        )
        build_export(str(request.pk))
        first = ExportRequest.objects.get(pk=request.pk).storage_key
        second_result = build_export(str(request.pk))
        self.assertEqual(second_result["status"], "already_ready")
        self.assertEqual(ExportRequest.objects.get(pk=request.pk).storage_key, first)

    def test_build_export_refuses_an_expired_request(self):
        from apps.gdpr.tasks import build_export

        request = ExportRequest.objects.create(
            user=self.user, expires_at=timezone.now() - timedelta(minutes=1)
        )
        result = build_export(str(request.pk))
        request.refresh_from_db()
        self.assertEqual(result["status"], "expired")
        self.assertEqual(request.status, ExportRequest.Status.FAILED)
        self.assertEqual(self.storage.objects, {})

    def test_purge_deletes_expired_objects_and_rows(self):
        from apps.gdpr.tasks import build_export, purge_expired_exports

        expired = ExportRequest.objects.create(
            user=self.user, expires_at=timezone.now() - timedelta(minutes=1)
        )
        build_export.__wrapped__  # exists; tasks are called directly elsewhere
        # Simulate a completed-but-expired export.
        expired.storage_key = "gdpr-private-data/orphan.json.gz"
        expired.status = ExportRequest.Status.READY
        expired.save(update_fields=["storage_key", "status"])
        self.storage.objects[expired.storage_key] = b"stale"

        live = ExportRequest.objects.create(
            user=self.user, expires_at=timezone.now() + timedelta(hours=1)
        )
        result = purge_expired_exports()
        self.assertEqual(result["purged"], 1)
        self.assertIn(expired.storage_key, self.storage.deleted)
        self.assertFalse(ExportRequest.objects.filter(pk=expired.pk).exists())
        self.assertTrue(ExportRequest.objects.filter(pk=live.pk).exists())

    def test_purge_leaves_unexpired_exports_alone(self):
        from apps.gdpr.tasks import purge_expired_exports

        live = ExportRequest.objects.create(
            user=self.user, expires_at=timezone.now() + timedelta(hours=1)
        )
        live.storage_key = "gdpr-private-data/live.json.gz"
        live.status = ExportRequest.Status.READY
        live.save(update_fields=["storage_key", "status"])
        self.storage.objects[live.storage_key] = b"current"
        purge_expired_exports()
        self.assertEqual(self.storage.deleted, [])
        self.assertIn(live.storage_key, self.storage.objects)

    # --- link email delivery --------------------------------------------

    def test_link_email_task_sends_signed_url_to_account_email(self):
        from django.core import mail

        from apps.gdpr.tasks import send_export_link_email

        export = ExportRequest.objects.create(
            user=self.user, expires_at=timezone.now() + timedelta(hours=1)
        )
        export.storage_key = "gdpr-private-data/ready.json.gz"
        export.status = ExportRequest.Status.READY
        export.save(update_fields=["storage_key", "status"])

        result = send_export_link_email(str(export.pk), 3600)
        self.assertEqual(result["status"], "sent")
        self.assertEqual(len(mail.outbox), 1)
        message = mail.outbox[0]
        self.assertEqual(message.to, [self.user.email])
        self.assertIn("X-Amz-Signature", message.body)
        self.assertNotIn("seaweedfs", message.body.split("https://")[0])

    def test_link_email_task_skips_expired_export(self):
        from django.core import mail

        from apps.gdpr.tasks import send_export_link_email

        export = ExportRequest.objects.create(
            user=self.user, expires_at=timezone.now() - timedelta(minutes=1)
        )
        export.storage_key = "gdpr-private-data/stale.json.gz"
        export.status = ExportRequest.Status.READY
        export.save(update_fields=["storage_key", "status"])

        result = send_export_link_email(str(export.pk), 3600)
        self.assertEqual(result["status"], "skipped")
        self.assertEqual(mail.outbox, [])

    def test_link_email_task_skips_missing_export(self):
        from django.core import mail

        from apps.gdpr.tasks import send_export_link_email

        result = send_export_link_email(str(uuid.uuid4()), 3600)
        self.assertEqual(result["status"], "missing")
        self.assertEqual(mail.outbox, [])

    def test_link_email_task_skips_account_without_email(self):
        from django.core import mail

        from apps.gdpr.tasks import send_export_link_email

        user = User.objects.create_user(username="nomail", email="", password="p")
        export = ExportRequest.objects.create(
            user=user, expires_at=timezone.now() + timedelta(hours=1)
        )
        export.storage_key = "gdpr-private-data/ready.json.gz"
        export.status = ExportRequest.Status.READY
        export.save(update_fields=["storage_key", "status"])

        result = send_export_link_email(str(export.pk), 3600)
        self.assertEqual(result["status"], "no_email")
        self.assertEqual(mail.outbox, [])

    def test_link_email_task_propagates_smtp_failure_without_touching_export(self):
        """Called directly (no worker), self.retry() re-raises the original
        error instead of scheduling; inside a worker the same line schedules a
        retry with backoff. Either way the export row must be untouched: the
        archive is fine, only its delivery failed."""
        import smtplib

        from apps.gdpr.tasks import send_export_link_email

        export = ExportRequest.objects.create(
            user=self.user, expires_at=timezone.now() + timedelta(hours=1)
        )
        export.storage_key = "gdpr-private-data/ready.json.gz"
        export.status = ExportRequest.Status.READY
        export.save(update_fields=["storage_key", "status"])

        with patch(
            "apps.gdpr.services.exports.send_mail",
            side_effect=smtplib.SMTPException("connection refused"),
        ):
            with self.assertRaises(smtplib.SMTPException):
                send_export_link_email(str(export.pk), 3600)
        export.refresh_from_db()
        self.assertEqual(export.status, ExportRequest.Status.READY)
        self.assertEqual(export.storage_key, "gdpr-private-data/ready.json.gz")


@override_settings(CACHES=CACHES)
class ExportActivityTests(APITestCase):
    """GDPR audit trail: every action on personal data leaves an activity row.

    Reads (list/status) intentionally log nothing -- polling the status endpoint
    must not flood the audit trail. Everything that moves, copies, or deletes
    personal data does, as do terminal task failures.
    """

    def setUp(self):
        self.enterContext(
            patch("apps.notifications.tasks.notify_export_link_emailed.delay")
        )
        self.storage = FakeExportStorage()
        self.client = APIClient()
        self.user = self._make_user("auditor")
        self._login(self.user)
        for target in ("apps.gdpr.services.exporter.get_gdpr_exports_storage",):
            p = patch(target, return_value=self.storage)
            p.start()
            self.addCleanup(p.stop)
        cache.clear()

    def _make_user(self, username, email=None):
        user = User.objects.create_user(
            username=username, email=email or f"{username}@example.com", password="p"
        )
        EmailAddress.objects.create(
            user=user, email=user.email, verified=True, primary=True
        )
        return user

    def _login(self, user):
        from rest_framework_simplejwt.tokens import AccessToken

        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(user)}"
        )

    def _events(self, event_type):
        from apps.activity.choices import EventType  # noqa: F401 (re-export check)
        from apps.activity.models import Activity

        return Activity.objects.filter(user=self.user, event_type=event_type)

    def test_request_logs_export_requested(self):
        from apps.activity.choices import EventType

        with (
            patch("apps.gdpr.tasks.build_export.delay"),
            self.captureOnCommitCallbacks(execute=True),
        ):
            response = self.client.post(
                reverse("gdpr-export-collection"), {}, format="json"
            )
        self.assertEqual(response.status_code, status.HTTP_202_ACCEPTED)
        rows = self._events(EventType.EXPORT_REQUESTED)
        self.assertEqual(rows.count(), 1)
        self.assertEqual(rows.first().properties["export.id"], response.data["id"])

    def test_list_and_detail_log_nothing(self):
        request = ExportRequest.objects.create(
            user=self.user, expires_at=timezone.now() + timedelta(hours=1)
        )
        key, size = ExportStorageService.store(self.user, request)
        request.mark_ready(key, size)

        self.client.get(reverse("gdpr-export-collection"))
        self.client.get(reverse("gdpr-export-detail", args=[request.pk]))
        from apps.activity.models import Activity

        self.assertEqual(Activity.objects.filter(user=self.user).count(), 0)

    def test_download_logs_export_downloaded(self):
        from apps.activity.choices import EventType

        request = ExportRequest.objects.create(
            user=self.user, expires_at=timezone.now() + timedelta(hours=1)
        )
        key, size = ExportStorageService.store(self.user, request)
        request.mark_ready(key, size)

        response = self.client.get(reverse("gdpr-export-download", args=[request.pk]))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        rows = self._events(EventType.EXPORT_DOWNLOADED)
        self.assertEqual(rows.count(), 1)
        self.assertEqual(rows.first().properties["export.id"], str(request.pk))

    def test_link_request_logs_export_link_requested(self):
        from apps.activity.choices import EventType

        request = ExportRequest.objects.create(
            user=self.user, expires_at=timezone.now() + timedelta(hours=1)
        )
        key, size = ExportStorageService.store(self.user, request)
        request.mark_ready(key, size)

        with (
            patch("apps.gdpr.tasks.send_export_link_email.delay"),
            self.captureOnCommitCallbacks(execute=True),
        ):
            response = self.client.post(
                reverse("gdpr-export-link", args=[request.pk]), {}, format="json"
            )
        self.assertEqual(response.status_code, status.HTTP_202_ACCEPTED)
        rows = self._events(EventType.EXPORT_LINK_REQUESTED)
        self.assertEqual(rows.count(), 1)
        self.assertEqual(rows.first().properties["export.id"], str(request.pk))

    def test_revoke_logs_export_revoked(self):
        from apps.activity.choices import EventType

        request = ExportRequest.objects.create(
            user=self.user, expires_at=timezone.now() + timedelta(hours=1)
        )
        key, size = ExportStorageService.store(self.user, request)
        request.mark_ready(key, size)

        response = self.client.delete(reverse("gdpr-export-revoke", args=[request.pk]))
        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)
        rows = self._events(EventType.EXPORT_REVOKED)
        self.assertEqual(rows.count(), 1)
        self.assertEqual(rows.first().properties["export.id"], str(request.pk))

    def test_build_terminal_failure_logs_export_build_failed(self):
        from apps.activity.choices import EventType
        from apps.gdpr.tasks import build_export

        request = ExportRequest.objects.create(
            user=self.user, expires_at=timezone.now() + timedelta(hours=1)
        )
        with (
            patch.object(
                ExportStorageService, "store", side_effect=RuntimeError("disk gone")
            ),
            patch.object(build_export, "max_retries", 0),
        ):
            result = build_export(str(request.pk))
        self.assertEqual(result["status"], "failed")
        rows = self._events(EventType.EXPORT_BUILD_FAILED)
        self.assertEqual(rows.count(), 1)
        self.assertEqual(rows.first().properties["export.id"], str(request.pk))

    def test_link_email_sent_logs_export_link_emailed(self):
        from django.core import mail

        from apps.activity.choices import EventType
        from apps.gdpr.tasks import send_export_link_email

        request = ExportRequest.objects.create(
            user=self.user, expires_at=timezone.now() + timedelta(hours=1)
        )
        request.storage_key = "gdpr-private-data/ready.json.gz"
        request.status = ExportRequest.Status.READY
        request.save(update_fields=["storage_key", "status"])
        self.storage.objects[request.storage_key] = b"archive"

        result = send_export_link_email(str(request.pk), 3600)
        self.assertEqual(result["status"], "sent")
        self.assertEqual(len(mail.outbox), 1)
        # The emailed link is a working signed URL, not the unsigned storage url.
        self.assertIn("X-Amz-Signature", mail.outbox[0].body)
        rows = self._events(EventType.EXPORT_LINK_EMAILED)
        self.assertEqual(rows.count(), 1)
        self.assertEqual(rows.first().properties["export.id"], str(request.pk))

    def test_link_email_terminal_failure_logs_export_link_failed(self):
        import smtplib

        from apps.activity.choices import EventType
        from apps.gdpr.tasks import send_export_link_email

        request = ExportRequest.objects.create(
            user=self.user, expires_at=timezone.now() + timedelta(hours=1)
        )
        request.storage_key = "gdpr-private-data/ready.json.gz"
        request.status = ExportRequest.Status.READY
        request.save(update_fields=["storage_key", "status"])

        with (
            patch(
                "apps.gdpr.services.exports.send_mail",
                side_effect=smtplib.SMTPException("connection refused"),
            ),
            patch.object(send_export_link_email, "max_retries", 0),
        ):
            result = send_export_link_email(str(request.pk), 3600)
        self.assertEqual(result["status"], "failed")
        rows = self._events(EventType.EXPORT_LINK_FAILED)
        self.assertEqual(rows.count(), 1)
        self.assertEqual(rows.first().properties["export.id"], str(request.pk))


class CollectorContentTests(APITestCase):
    """What the archive contains, and what it must never contain."""

    def setUp(self):
        self.user = User.objects.create_user(
            username="subject", email="subject@example.com", password="p"
        )
        EmailAddress.objects.create(
            user=self.user, email=self.user.email, verified=True, primary=True
        )
        self.other = User.objects.create_user(
            username="other", email="other@example.com", password="p"
        )
        self.media = Media.objects.create(tmdb_id=7, media_type="movie", title="Film")

    def test_profile_omits_the_password_hash(self):
        data = ExportCollectorService.collect(self.user)["profile"]
        self.assertNotIn("password", data)
        self.assertIn("username", data)

    def test_profile_includes_the_identifying_fields(self):
        data = ExportCollectorService.collect(self.user)["profile"]
        for field in ("id", "username", "email", "bio", "language", "timezone"):
            self.assertIn(field, data)

    def test_social_account_tokens_are_stripped(self):
        SocialAccount.objects.create(
            user=self.user,
            provider="google",
            uid="g-1",
            extra_data={
                "picture": "https://example.test/p.png",
                "access_token": "SECRET-ACCESS",
                "refresh_token": "SECRET-REFRESH",
            },
        )
        data = ExportCollectorService.collect(self.user)
        rendered = json.dumps(data)
        self.assertNotIn("SECRET-ACCESS", rendered)
        self.assertNotIn("SECRET-REFRESH", rendered)
        # The image URL is user-recognisable, so it stays.
        self.assertIn("p.png", rendered)

    def test_mfa_secret_is_not_exported(self):
        import pyotp
        from dj_rest_auth.mfa.models import Authenticator

        Authenticator.objects.create(
            user=self.user,
            type=Authenticator.Type.TOTP,
            data={"secret": pyotp.random_base32(), "name": "Phone"},
        )
        data = ExportCollectorService.collect(self.user)
        rendered = json.dumps(data)
        self.assertNotIn("secret", rendered)
        self.assertEqual(data["two_factor_devices"][0]["name"], "Phone")

    def test_only_own_messages_are_included(self):
        conversation = Conversation.objects.create(created_by=self.user, name="dm")
        ConversationParticipant.objects.create(
            user=self.user, conversation=conversation
        )
        ConversationParticipant.objects.create(
            user=self.other, conversation=conversation
        )
        Message.objects.create(sender=self.user, conversation=conversation, body="mine")
        Message.objects.create(
            sender=self.other, conversation=conversation, body="theirs"
        )

        data = ExportCollectorService.collect(self.user)["messages"]
        self.assertEqual(len(data), 1)
        bodies = [m["body"] for m in data[0]["messages"]]
        self.assertEqual(bodies, ["mine"])
        self.assertNotIn("theirs", json.dumps(data))

    def test_messages_from_deleted_senders_are_excluded(self):
        """sender is SET_NULL, so a departed member's messages have no owner."""
        conversation = Conversation.objects.create(created_by=self.user, name="dm")
        ConversationParticipant.objects.create(
            user=self.user, conversation=conversation
        )
        Message.objects.create(sender=None, conversation=conversation, body="orphan")
        data = ExportCollectorService.collect(self.user)["messages"]
        self.assertNotIn("orphan", json.dumps(data))

    def test_soft_deleted_posts_are_included_but_blanked(self):
        Post.objects.create(
            author=self.user,
            media=self.media,
            title="retracted",
            body="sensitive text",
            is_deleted=True,
            path="a",
            depth=0,
        )
        posts = ExportCollectorService.collect(self.user)["posts"]
        self.assertEqual(len(posts), 1)
        self.assertIsNone(posts[0]["body"])
        self.assertTrue(posts[0]["is_deleted"])
        self.assertNotIn("sensitive text", json.dumps(posts))

    def test_live_posts_keep_their_body(self):
        Post.objects.create(
            author=self.user,
            media=self.media,
            title="live",
            body="public text",
            path="b",
            depth=0,
        )
        posts = ExportCollectorService.collect(self.user)["posts"]
        self.assertEqual(posts[0]["body"], "public text")

    def test_block_reason_about_another_person_is_not_exported(self):
        Block.objects.create(
            blocker=self.user, blocked=self.other, reason="note about them"
        )
        data = ExportCollectorService.collect(self.user)["connections"]
        self.assertNotIn("note about them", json.dumps(data))
        self.assertEqual(data["blocked"][0]["username"], "other")

    def test_notifications_reduce_the_actor_to_a_username(self):
        post = Post.objects.create(
            author=self.other, media=self.media, title="t", body="b", path="c", depth=0
        )
        Notification.objects.create(
            recipient=self.user,
            actor=self.other,
            event_type="liked",
            content_type=ContentType.objects.get_for_model(Post),
            object_id=str(post.pk),
        )
        notifications = ExportCollectorService.collect(self.user)["notifications"]
        self.assertEqual(notifications[0]["from_user"], "other")
        # No whole actor profile is embedded.
        self.assertNotIn("actor", notifications[0])

    def test_watchlist_items_are_reachable_through_the_watchlist(self):
        # A fresh account: setUp's user may already have an auto-created default
        # list, and the assertion here is about the item being reachable.
        subject = User.objects.create_user(
            username="wl", email="wl@example.com", password="p"
        )
        watchlist = Watchlist.objects.create(
            user=subject, name="mine", visibility="private"
        )
        WatchlistItem.objects.create(watchlist=watchlist, media=self.media)
        watchlists = ExportCollectorService.collect(subject)["watchlists"]
        # Every list is present, including the default one the post_save signal
        # creates for each new account.
        self.assertGreaterEqual(len(watchlists), 1)
        named = next(w for w in watchlists if w["name"] == "mine")
        self.assertEqual(len(named["items"]), 1)
        self.assertEqual(named["visibility"], "private")

    def test_activity_is_included(self):
        Activity.objects.create(
            user=self.user,
            event_type="page_view",
            session="s1",
            properties={"path": "/feed"},
        )
        activity = ExportCollectorService.collect(self.user)["activity"]
        self.assertEqual(len(activity), 1)
        self.assertEqual(activity[0]["type"], "page_view")

    def test_follows_and_reactions_are_included(self):
        Follow.objects.create(follower=self.user, following=self.other)
        Reaction.objects.create(user=self.user, kind="like", media=self.media)
        post = Post.objects.create(
            author=self.other, media=self.media, title="t", body="b", path="d", depth=0
        )
        PostVote.objects.create(user=self.user, post=post, value=1)
        data = ExportCollectorService.collect(self.user)
        self.assertEqual(len(data["connections"]["following"]), 1)
        self.assertEqual(len(data["reactions"]["reactions"]), 1)
        self.assertEqual(len(data["reactions"]["votes"]), 1)

    def test_ai_gateway_interactions_are_excluded(self):
        from apps.ai_gateway.models import Interaction

        Interaction.objects.create(
            user_id=str(self.user.pk),
            tmdb_id=7,
            content_type="movie",
            action="rate",
            rating_value=4.0,
        )
        rendered = json.dumps(ExportCollectorService.collect(self.user))
        self.assertNotIn("ai_gateway", rendered)
        self.assertNotIn("Interaction", rendered)

    def test_archive_is_gzipped_json_with_a_manifest(self):
        body = ExportStorageService.build_archive(self.user)
        payload = json.loads(gzip.decompress(body))
        self.assertIn("generated_at", payload)
        self.assertEqual(payload["schema_version"], 1)
        self.assertIn("profile", payload["data"])

    def test_no_internal_names_leak_into_export_keys(self):
        """Export files leave our perimeter, so their keys must not mirror the
        backend 1:1. This walks every *key* -- never values, which legitimately
        contain words like "/feed" -- and fails if an internal name appears.

        Every section is seeded below. Without data, keys that only appear on
        populated relations (messages, votes, items, ...) would never be
        emitted and the test would pass vacuously -- exactly the failure mode
        this guards against.
        """
        import pyotp
        from dj_rest_auth.mfa.models import Authenticator

        self.user.avatar_key = "probe/avatar.png"
        self.user.save(update_fields=["avatar_key"])
        SocialAccount.objects.create(
            user=self.user,
            provider="google",
            uid="g-1",
            extra_data={"picture": "https://example.test/p.png"},
        )
        Authenticator.objects.create(
            user=self.user,
            type=Authenticator.Type.TOTP,
            data={"secret": pyotp.random_base32(), "name": "Phone"},
        )
        Activity.objects.create(
            user=self.user,
            event_type="page_view",
            session="s1",
            properties={"path": "/feed"},
        )
        Post.objects.create(
            author=self.user,
            media=self.media,
            title="t",
            body="b",
            path="a",
            depth=0,
        )
        conversation = Conversation.objects.create(created_by=self.user, name="dm")
        ConversationParticipant.objects.create(
            user=self.user, conversation=conversation
        )
        Message.objects.create(sender=self.user, conversation=conversation, body="mine")
        notified_post = Post.objects.create(
            author=self.other,
            media=self.media,
            title="t",
            body="b",
            path="n",
            depth=0,
        )
        Notification.objects.create(
            recipient=self.user,
            actor=self.other,
            event_type="liked",
            content_type=ContentType.objects.get_for_model(Post),
            object_id=str(notified_post.pk),
        )
        Follow.objects.create(follower=self.user, following=self.other)
        Block.objects.create(blocker=self.user, blocked=self.other)
        watchlist = Watchlist.objects.create(user=self.user, name="mine")
        WatchlistItem.objects.create(watchlist=watchlist, media=self.media)
        from apps.preferences.models import MediaPreference

        MediaPreference.objects.create(user=self.user, media=self.media, rate=4.0)
        Reaction.objects.create(user=self.user, kind="like", media=self.media)
        PostVote.objects.create(
            user=self.user,
            post=Post.objects.create(
                author=self.other,
                media=self.media,
                title="t",
                body="b",
                path="c",
                depth=0,
            ),
            value=1,
        )

        internal_names = {
            # storage layout
            "avatar_key",
            # model names
            "social_graph",
            "post_votes",
            "mfa_devices",
            "social_token_count",
            # framework field names
            "my_messages",
            "actor_username",
            "created_by_self",
            "extra_data",
            "event_type",
            # tree internals
            "path",
            "depth",
        }

        # Opaque blobs whose inner keys are data, not schema: activity
        # properties/context carry whatever the tracker logged (e.g. a page
        # path), and provider_profile carries IdP fields. Their contents must
        # not be scanned -- only the keys we emit are under test.
        opaque = {"properties", "context", "provider_profile"}

        def keys(node, found):
            if isinstance(node, dict):
                for k, v in node.items():
                    found.add(k)
                    if k not in opaque:
                        keys(v, found)
            elif isinstance(node, list):
                for v in node:
                    keys(v, found)

        found = set()
        keys(ExportCollectorService.collect(self.user), found)
        leaked = found & internal_names
        self.assertEqual(leaked, set(), f"internal names in export keys: {leaked}")

    def test_public_section_names_are_stable(self):
        """Pin the renamed schema so a future change is deliberate, not drift."""
        data = ExportCollectorService.collect(self.user)
        self.assertEqual(
            sorted(data),
            sorted(
                [
                    "profile",
                    "emails",
                    "connected_accounts",
                    "linked_login_count",
                    "two_factor_devices",
                    "activity",
                    "posts",
                    "messages",
                    "notifications",
                    "connections",
                    "watchlists",
                    "preferences",
                    "reactions",
                ]
            ),
        )


class ExportFixtures:
    def setUp(self):
        super().setUp()
        self.notification_delay = self.enterContext(
            patch("apps.notifications.tasks.notify_export_link_emailed.delay")
        )
        cache.clear()
        self.addCleanup(cache.clear)
        self.user = User.objects.create_user(
            username="export-owner", email="owner@example.com"
        )
        EmailAddress.objects.create(
            user=self.user, email=self.user.email, verified=True, primary=True
        )
        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(self.user)}"
        )
        self.storage = FakeExportStorage()
        self.enterContext(
            patch(
                "apps.gdpr.services.exporter.get_gdpr_exports_storage",
                return_value=self.storage,
            )
        )

    def export(self, **kwargs):
        defaults = {
            "user": self.user,
            "expires_at": timezone.now() + timedelta(hours=1),
        }
        defaults.update(kwargs)
        return ExportRequest.objects.create(**defaults)

    def ready_export(self, **kwargs):
        export = self.export(**kwargs)
        key = f"{export.user_id}/{export.pk}/archive.json.gz"
        self.storage.objects[key] = b"archive"
        export.mark_ready(key, 7)
        return export

    def events(self, event_type):
        return Activity.objects.filter(user=self.user, event_type=event_type)


@override_settings(CACHES=CACHES)
class ExportLinkNotificationTests(ExportFixtures, APITestCase):
    def test_successful_email_queues_only_recipient_and_export_ids(self):
        from django.core import mail

        export = self.ready_export()

        def queue(recipient_id, export_id):
            self.assertEqual(len(mail.outbox), 1)
            self.assertEqual(self.events(EventType.EXPORT_LINK_EMAILED).count(), 1)
            self.assertEqual(recipient_id, str(self.user.pk))
            self.assertEqual(export_id, str(export.pk))

        self.notification_delay.side_effect = queue
        self.assertEqual(
            send_export_link_email(str(export.pk), 3600), {"status": "sent"}
        )
        self.notification_delay.assert_called_once_with(
            str(self.user.pk), str(export.pk)
        )
        self.assertFalse(Notification.objects.exists())

    def test_email_and_notification_tasks_integrate_with_existing_inbox(self):
        from django.core import mail

        export = self.ready_export()
        self.notification_delay.side_effect = notify_export_link_emailed
        self.assertEqual(
            send_export_link_email(str(export.pk), 3600), {"status": "sent"}
        )
        self.assertEqual(len(mail.outbox), 1)
        response = self.client.get(reverse("notifications-list"))
        self.assertEqual(response.status_code, 200)
        notification = response.data["results"][0]
        self.assertEqual(notification["event_type"], "export_link_emailed")
        self.assertIsNone(notification["actor"])
        self.assertEqual(notification["subject"]["id"], str(export.pk))
        self.assertEqual(NotificationService.unread_count(self.user), 1)
        self.assertNotIn("X-Amz-Signature", response.content.decode())
        self.assertNotIn(export.storage_key, response.content.decode())

    def test_zero_emails_sent_is_a_failure_without_success_audit_or_notification(self):
        export = self.ready_export()
        with (
            patch("apps.gdpr.services.exports.send_mail", return_value=0),
            patch.object(send_export_link_email, "max_retries", 0),
        ):
            result = send_export_link_email(str(export.pk), 3600)
        self.assertEqual(result, {"status": "failed"})
        self.notification_delay.assert_not_called()
        self.assertFalse(self.events(EventType.EXPORT_LINK_EMAILED).exists())
        self.assertEqual(self.events(EventType.EXPORT_LINK_FAILED).count(), 1)
        export.refresh_from_db()
        self.assertEqual(export.status, "ready")

    def test_smtp_failure_does_not_queue_a_success_notification(self):
        export = self.ready_export()
        with patch("apps.gdpr.services.exports.send_mail", side_effect=OSError("smtp")):
            with self.assertRaises(OSError):
                send_export_link_email(str(export.pk), 3600)
        self.notification_delay.assert_not_called()
        self.assertFalse(self.events(EventType.EXPORT_LINK_EMAILED).exists())

    def test_skipped_or_missing_exports_do_not_queue_notifications(self):
        for export_status in ("pending", "failed", "expired", "missing", "no_email"):
            export = self.export(status="ready")
            export_id = export.pk
            if export_status == "missing":
                export.delete()
            elif export_status == "expired":
                ExportRequest.objects.filter(pk=export.pk).update(
                    expires_at=timezone.now() - timedelta(seconds=1)
                )
            elif export_status == "no_email":
                User.objects.filter(pk=self.user.pk).update(email="")
            else:
                ExportRequest.objects.filter(pk=export.pk).update(status=export_status)
            with self.subTest(status=export_status):
                result = send_export_link_email(str(export_id), 3600)
                self.assertIn(result["status"], ("skipped", "missing", "no_email"))
        self.notification_delay.assert_not_called()
        self.assertFalse(self.events(EventType.EXPORT_LINK_EMAILED).exists())

    def test_building_and_queueing_email_do_not_create_a_sent_notification(self):
        export = self.export()
        self.assertEqual(ExportService.build(export.pk)["status"], "ready")
        with (
            patch("apps.gdpr.tasks.send_export_link_email.delay") as email_delay,
            self.captureOnCommitCallbacks(execute=True),
        ):
            response = self.client.post(reverse("gdpr-export-link", args=[export.pk]))
        self.assertEqual(response.status_code, 202)
        email_delay.assert_called_once()
        self.notification_delay.assert_not_called()
        self.assertFalse(Notification.objects.exists())

    def test_notification_broker_failure_does_not_retry_or_fail_successful_email(self):
        from django.core import mail

        export = self.ready_export()
        secret = "https://storage.invalid/archive?X-Amz-Signature=private"
        self.notification_delay.side_effect = ConnectionError(secret)
        with (
            patch.object(send_export_link_email, "retry") as retry,
            patch("apps.gdpr.services.exports.logger") as logger,
        ):
            result = send_export_link_email(str(export.pk), 3600)
        self.assertEqual(result, {"status": "sent"})
        self.assertEqual(len(mail.outbox), 1)
        retry.assert_not_called()
        logger.error.assert_called_once()
        self.assertNotIn(secret, str(logger.error.call_args))
        self.assertEqual(self.events(EventType.EXPORT_LINK_EMAILED).count(), 1)
        self.assertFalse(self.events(EventType.EXPORT_LINK_FAILED).exists())
        export.refresh_from_db()
        self.assertEqual(export.status, "ready")

    def test_notification_database_failure_retries_only_notification_creation(self):
        from django.core import mail

        export = self.ready_export()
        self.assertEqual(
            send_export_link_email(str(export.pk), 3600), {"status": "sent"}
        )
        with (
            patch.object(
                NotificationService,
                "notify_export_link_emailed",
                side_effect=RuntimeError("database"),
            ),
            patch.object(
                notify_export_link_emailed, "retry", side_effect=Retry()
            ) as retry,
        ):
            with self.assertRaises(Retry):
                notify_export_link_emailed(str(self.user.pk), str(export.pk))
        self.assertEqual(retry.call_args.kwargs["countdown"], 30)
        self.assertEqual(len(mail.outbox), 1)
        self.assertFalse(Notification.objects.exists())
        self.assertEqual(
            notify_export_link_emailed(str(self.user.pk), str(export.pk)),
            {"status": "notified"},
        )
        self.assertEqual(Notification.objects.count(), 1)
        self.assertEqual(len(mail.outbox), 1)

    def test_repeated_requested_emails_do_not_duplicate_or_unread_the_notification(
        self,
    ):
        from django.core import mail

        export = self.ready_export()
        self.notification_delay.side_effect = notify_export_link_emailed
        send_export_link_email(str(export.pk), 3600)
        notification = Notification.objects.get()
        NotificationService.mark_read(self.user, notification.pk)
        send_export_link_email(str(export.pk), 3600)
        self.assertEqual(len(mail.outbox), 2)
        self.assertEqual(Notification.objects.count(), 1)
        notification.refresh_from_db()
        self.assertTrue(notification.read)

    def test_notification_retry_backoff_and_terminal_failure_do_not_resend_email(self):
        self.assertEqual(notify_export_link_emailed.max_retries, 3)
        export = self.ready_export()
        with (
            patch.object(
                NotificationService,
                "notify_export_link_emailed",
                side_effect=RuntimeError("database"),
            ),
            patch("apps.gdpr.services.exports.send_mail") as send,
        ):
            for retries in range(4):
                with (
                    self.subTest(retries=retries),
                    patch.object(
                        notify_export_link_emailed, "retry", side_effect=Retry()
                    ) as retry,
                ):
                    notify_export_link_emailed.push_request(retries=retries)
                    try:
                        if retries == 3:
                            self.assertEqual(
                                notify_export_link_emailed.run(
                                    str(self.user.pk), str(export.pk)
                                ),
                                {"status": "failed"},
                            )
                            retry.assert_not_called()
                        else:
                            with self.assertRaises(Retry):
                                notify_export_link_emailed.run(
                                    str(self.user.pk), str(export.pk)
                                )
                            self.assertEqual(
                                retry.call_args.kwargs["countdown"], 30 * 2**retries
                            )
                    finally:
                        notify_export_link_emailed.pop_request()
        send.assert_not_called()


@override_settings(CACHES=CACHES)
class ExportDispatchTests(ExportFixtures, APITransactionTestCase):
    def test_build_dispatch_waits_for_commit(self):
        with patch("apps.gdpr.tasks.build_export.delay") as delay:
            with transaction.atomic():
                export = ExportService.request_export(self.user)
                delay.assert_not_called()
            delay.assert_called_once_with(str(export.pk))

    def test_rollback_removes_request_audit_and_callback(self):
        with patch("apps.gdpr.tasks.build_export.delay") as delay:
            with self.assertRaises(RuntimeError), transaction.atomic():
                ExportService.request_export(self.user)
                raise RuntimeError("rollback")
            delay.assert_not_called()
        self.assertFalse(ExportRequest.objects.exists())
        self.assertFalse(self.events(EventType.EXPORT_REQUESTED).exists())

    def test_build_broker_failure_returns_safe_503_and_marks_failed(self):
        with patch(
            "apps.gdpr.tasks.build_export.delay",
            side_effect=ConnectionError("private broker credentials"),
        ):
            response = self.client.post(reverse("gdpr-export-collection"))
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("private broker credentials", response.content.decode())
        export = ExportRequest.objects.get(user=self.user)
        self.assertEqual(export.status, ExportRequest.Status.FAILED)
        self.assertEqual(self.events(EventType.EXPORT_REQUESTED).count(), 1)
        self.assertEqual(self.events(EventType.EXPORT_BUILD_FAILED).count(), 1)
        self.assertFalse(response.json()["success"])

    def test_link_dispatch_waits_for_commit_and_rollback_cancels_it(self):
        export = self.ready_export()
        with patch("apps.gdpr.tasks.send_export_link_email.delay") as delay:
            with self.assertRaises(RuntimeError), transaction.atomic():
                ExportService.request_link(self.user, export.pk)
                delay.assert_not_called()
                raise RuntimeError("rollback")
            delay.assert_not_called()
            self.assertFalse(self.events(EventType.EXPORT_LINK_REQUESTED).exists())
            with transaction.atomic():
                ttl = ExportService.request_link(self.user, export.pk)
                delay.assert_not_called()
            delay.assert_called_once_with(str(export.pk), ttl)

    def test_link_broker_failure_keeps_ready_archive_and_records_failure(self):
        export = self.ready_export()
        with patch(
            "apps.gdpr.tasks.send_export_link_email.delay",
            side_effect=ConnectionError("private broker credentials"),
        ):
            response = self.client.post(reverse("gdpr-export-link", args=[export.pk]))
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("private broker credentials", response.content.decode())
        export.refresh_from_db()
        self.assertEqual(export.status, ExportRequest.Status.READY)
        self.assertIn(export.storage_key, self.storage.objects)
        self.assertEqual(self.events(EventType.EXPORT_LINK_REQUESTED).count(), 1)
        self.assertEqual(self.events(EventType.EXPORT_LINK_FAILED).count(), 1)

    def test_archive_storage_runs_outside_a_transaction(self):
        export = self.export()
        store = ExportStorageService.store

        def upload(user, current):
            self.assertFalse(connection.in_atomic_block)
            return store(user, current)

        with patch.object(ExportStorageService, "store", side_effect=upload):
            self.assertEqual(ExportService.build(export.pk)["status"], "ready")

    def test_email_delivery_runs_outside_a_transaction(self):
        export = self.ready_export()

        def send(*args, **kwargs):
            self.assertFalse(connection.in_atomic_block)
            return 1

        with patch("apps.gdpr.services.exports.send_mail", side_effect=send):
            self.assertEqual(
                ExportService.send_link(export.pk, 3600), {"status": "sent"}
            )


@override_settings(CACHES=CACHES)
class ExportLifecycleTests(ExportFixtures, APITestCase):
    def test_expired_pending_request_is_not_reused(self):
        expired = self.export(expires_at=timezone.now() - timedelta(seconds=1))
        with (
            patch("apps.gdpr.tasks.build_export.delay") as delay,
            self.captureOnCommitCallbacks(execute=True),
        ):
            response = self.client.post(reverse("gdpr-export-collection"))
        self.assertEqual(response.status_code, 202)
        self.assertNotEqual(response.data["id"], str(expired.pk))
        delay.assert_called_once_with(response.data["id"])

    def test_pending_reuse_has_no_duplicate_audit_or_dispatch(self):
        pending = self.export()
        with (
            patch("apps.gdpr.tasks.build_export.delay") as delay,
            self.captureOnCommitCallbacks(execute=True) as callbacks,
        ):
            response = self.client.post(reverse("gdpr-export-collection"))
        self.assertEqual(response.data["id"], str(pending.pk))
        self.assertEqual(callbacks, [])
        delay.assert_not_called()
        self.assertFalse(self.events(EventType.EXPORT_REQUESTED).exists())

    def test_status_precedence_is_preserved_for_download_and_link(self):
        for export_status, expected in (
            ("pending", 202),
            ("failed", 409),
            ("ready", 410),
        ):
            export = self.export(
                status=export_status,
                error="internal failure",
                expires_at=timezone.now() - timedelta(seconds=1),
            )
            for name, method in (("download", "get"), ("link", "post")):
                with self.subTest(status=export_status, endpoint=name):
                    response = getattr(self.client, method)(
                        reverse(f"gdpr-export-{name}", args=[export.pk])
                    )
                    self.assertEqual(response.status_code, expected)
                    self.assertNotIn("internal failure", response.content.decode())
                    if expected == 202:
                        self.assertEqual(set(response.json()["data"]), {"detail"})

    def test_cookie_authenticated_writes_enforce_csrf(self):
        export = self.ready_export()
        browser = APIClient(enforce_csrf_checks=True)
        browser.cookies["access-token"] = str(AccessToken.for_user(self.user))
        routes = (
            ("post", reverse("gdpr-export-collection")),
            ("post", reverse("gdpr-export-link", args=[export.pk])),
            ("delete", reverse("gdpr-export-revoke", args=[export.pk])),
        )
        for method, url in routes:
            with self.subTest(url=url):
                self.assertEqual(getattr(browser, method)(url).status_code, 403)
        browser.get(reverse("gdpr-export-collection"))
        token = browser.cookies["csrftoken"].value
        with (
            patch("apps.gdpr.tasks.build_export.delay"),
            patch("apps.gdpr.tasks.send_export_link_email.delay"),
            self.captureOnCommitCallbacks(execute=True),
        ):
            for method, url in routes:
                with self.subTest(url=url):
                    response = getattr(browser, method)(url, HTTP_X_CSRFTOKEN=token)
                    self.assertIn(response.status_code, (202, 204))

    def test_request_audit_keeps_request_metadata(self):
        url = reverse("gdpr-export-collection")
        with self.captureOnCommitCallbacks(execute=False):
            response = self.client.post(
                url,
                REMOTE_ADDR="192.0.2.8",
                HTTP_USER_AGENT="GDPR client",
                HTTP_REFERER="https://example.com/settings",
            )
        event = self.events(EventType.EXPORT_REQUESTED).get()
        self.assertEqual(event.properties, {"export.id": response.data["id"]})
        self.assertEqual(
            event.context,
            {
                "ip": "192.0.2.8",
                "user_agent": "GDPR client",
                "referrer": "https://example.com/settings",
                "path": url,
            },
        )

    def test_download_handle_closes_when_audit_fails(self):
        export = self.ready_export()
        handle = BytesIO(b"archive")
        with (
            patch.object(ExportStorageService, "open", return_value=handle),
            patch(
                "apps.gdpr.views.log_with_req", side_effect=RuntimeError("audit failed")
            ),
        ):
            response = self.client.get(
                reverse("gdpr-export-download", args=[export.pk])
            )
        self.assertEqual(response.status_code, 500)
        self.assertTrue(handle.closed)
        self.assertNotIn("audit failed", response.content.decode())

    def test_download_handle_closes_with_response(self):
        export = self.ready_export()
        handle = BytesIO(b"archive")
        with patch.object(ExportStorageService, "open", return_value=handle):
            response = self.client.get(
                reverse("gdpr-export-download", args=[export.pk])
            )
        self.assertEqual(response["Content-Type"], "application/gzip")
        self.assertFalse(handle.closed)
        self.assertEqual(b"".join(response.streaming_content), b"archive")
        self.assertTrue(handle.closed)

    def test_missing_file_and_storage_failure_have_different_statuses(self):
        export = self.ready_export()
        failures = (
            (FileNotFoundError("missing"), 410),
            (OSError("storage secret"), 503),
            (EndpointConnectionError(endpoint_url="http://storage.internal"), 503),
            (
                ClientError(
                    {"Error": {"Code": "AccessDenied", "Message": "storage secret"}},
                    "HeadObject",
                ),
                503,
            ),
            (RuntimeError("storage secret"), 500),
        )
        for error, expected in failures:
            with (
                self.subTest(error=type(error).__name__),
                patch.object(self.storage, "open", side_effect=error),
            ):
                response = self.client.get(
                    reverse("gdpr-export-download", args=[export.pk])
                )
                self.assertEqual(response.status_code, expected)
                self.assertNotIn("storage secret", response.content.decode())
        self.assertFalse(self.events(EventType.EXPORT_DOWNLOADED).exists())

    def test_revoke_failure_keeps_row_key_and_object_for_retry(self):
        export = self.ready_export()
        key = export.storage_key
        url = reverse("gdpr-export-revoke", args=[export.pk])
        with patch.object(
            self.storage, "delete", side_effect=OSError("storage secret")
        ):
            response = self.client.delete(url)
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("storage secret", response.content.decode())
        export.refresh_from_db()
        self.assertEqual(export.storage_key, key)
        self.assertIn(key, self.storage.objects)
        self.assertFalse(self.events(EventType.EXPORT_REVOKED).exists())
        self.assertEqual(self.client.delete(url).status_code, 204)
        self.assertFalse(ExportRequest.objects.filter(pk=export.pk).exists())

    def test_revoke_succeeds_when_file_is_already_missing(self):
        export = self.ready_export()
        with patch.object(self.storage, "delete", side_effect=FileNotFoundError):
            response = self.client.delete(
                reverse("gdpr-export-revoke", args=[export.pk])
            )
        self.assertEqual(response.status_code, 204)
        self.assertFalse(ExportRequest.objects.filter(pk=export.pk).exists())

    def test_purge_retains_storage_failures_and_continues_other_rows(self):
        expires_at = timezone.now() - timedelta(seconds=1)
        removable = self.ready_export(expires_at=expires_at)
        retained = self.ready_export(expires_at=expires_at)
        live = self.ready_export()
        delete = self.storage.delete

        def remove(key):
            if key == retained.storage_key:
                raise OSError("storage unavailable")
            delete(key)

        with patch.object(self.storage, "delete", side_effect=remove):
            self.assertEqual(purge_expired_exports(), {"purged": 1})
        self.assertFalse(ExportRequest.objects.filter(pk=removable.pk).exists())
        self.assertTrue(ExportRequest.objects.filter(pk=retained.pk).exists())
        self.assertTrue(ExportRequest.objects.filter(pk=live.pk).exists())
        self.assertEqual(
            set(self.storage.objects), {retained.storage_key, live.storage_key}
        )
        self.assertEqual(purge_expired_exports(), {"purged": 1})

    def test_user_purge_is_scoped_and_keeps_failed_deletions(self):
        removable = self.ready_export()
        retained = self.ready_export()
        other = User.objects.create_user(username="other-export-owner")
        theirs = self.ready_export(user=other)
        delete = self.storage.delete

        def remove(key):
            if key == retained.storage_key:
                raise OSError("storage unavailable")
            delete(key)

        with patch.object(self.storage, "delete", side_effect=remove):
            self.assertEqual(
                purge_expired_exports_for_user(self.user.pk), {"removed": 1}
            )
        self.assertFalse(ExportRequest.objects.filter(pk=removable.pk).exists())
        self.assertTrue(ExportRequest.objects.filter(pk=retained.pk).exists())
        self.assertTrue(ExportRequest.objects.filter(pk=theirs.pk).exists())

    def test_purge_respects_batch_size(self):
        for _ in range(3):
            self.export(expires_at=timezone.now() - timedelta(seconds=1))
        self.assertEqual(ExportService.purge_expired(batch_size=2), 2)
        self.assertEqual(ExportRequest.objects.count(), 1)

    def test_link_lifetime_is_bounded_at_queue_and_delivery_time(self):
        now = timezone.now()
        export = self.ready_export(expires_at=now + timedelta(seconds=90))
        with (
            patch("apps.gdpr.services.exports.timezone.now", return_value=now),
            patch("apps.gdpr.tasks.send_export_link_email.delay") as delay,
            self.captureOnCommitCallbacks(execute=True),
        ):
            response = self.client.post(reverse("gdpr-export-link", args=[export.pk]))
        self.assertEqual(response.data["expires_in"], 90)
        delay.assert_called_once_with(str(export.pk), 90)
        with (
            patch(
                "apps.gdpr.services.exports.timezone.now",
                return_value=now + timedelta(seconds=60),
            ),
            patch.object(
                ExportStorageService, "presigned_url", return_value="signed"
            ) as sign,
            patch("apps.gdpr.services.exports.send_mail", return_value=1) as send,
        ):
            self.assertEqual(
                send_export_link_email(str(export.pk), 90), {"status": "sent"}
            )
        sign.assert_called_once_with(export.storage_key, 30)
        self.assertIn("expires in 30 seconds", send.call_args.args[1])
        self.assertNotIn("signed", response.content.decode())

    def test_link_with_less_than_one_second_remaining_is_not_signed(self):
        now = timezone.now()
        export = self.ready_export(expires_at=now + timedelta(milliseconds=500))
        with (
            patch("apps.gdpr.services.exports.timezone.now", return_value=now),
            patch.object(ExportStorageService, "presigned_url") as sign,
        ):
            response = self.client.post(reverse("gdpr-export-link", args=[export.pk]))
            self.assertEqual(
                ExportService.send_link(export.pk, 3600), {"status": "skipped"}
            )
        self.assertEqual(response.status_code, 410)
        sign.assert_not_called()

    def test_storage_returned_key_is_published_instead_of_requested_name(self):
        export = self.export()

        def save(name, content, max_length=None):
            self.assertEqual(max_length, 500)
            key = f"renamed/{name}"
            self.storage.objects[key] = content.read()
            return key

        with patch.object(self.storage, "save", side_effect=save):
            result = ExportService.build(export.pk)
        export.refresh_from_db()
        self.assertEqual(result["status"], "ready")
        self.assertTrue(export.storage_key.startswith("renamed/"))
        self.assertEqual(set(self.storage.objects), {export.storage_key})
        self.assertEqual(
            export.size_bytes, len(self.storage.objects[export.storage_key])
        )

    def test_revoke_during_build_discards_the_uploaded_object(self):
        export = self.export()
        export_id = export.pk
        store = ExportStorageService.store

        def upload(user, current):
            result = store(user, current)
            ExportService.revoke(user, current.pk)
            return result

        with patch.object(ExportStorageService, "store", side_effect=upload):
            self.assertEqual(ExportService.build(export_id), {"status": "missing"})
        self.assertFalse(ExportRequest.objects.filter(pk=export_id).exists())
        self.assertEqual(self.storage.objects, {})
        self.assertEqual(len(self.storage.deleted), 1)

    def test_expiry_during_build_discards_the_uploaded_object(self):
        export = self.export()
        store = ExportStorageService.store

        def upload(user, current):
            result = store(user, current)
            ExportRequest.objects.filter(pk=current.pk).update(
                expires_at=timezone.now() - timedelta(seconds=1)
            )
            return result

        with patch.object(ExportStorageService, "store", side_effect=upload):
            self.assertEqual(ExportService.build(export.pk), {"status": "expired"})
        export.refresh_from_db()
        self.assertEqual(export.status, ExportRequest.Status.FAILED)
        self.assertEqual(export.storage_key, "")
        self.assertEqual(self.storage.objects, {})

    def test_failure_during_build_is_not_overwritten(self):
        export = self.export()
        store = ExportStorageService.store

        def upload(user, current):
            result = store(user, current)
            ExportService.fail_build(current.pk, "previous failure")
            return result

        with patch.object(ExportStorageService, "store", side_effect=upload):
            self.assertEqual(ExportService.build(export.pk), {"status": "failed"})
        export.refresh_from_db()
        self.assertEqual(export.error, "previous failure")
        self.assertEqual(export.storage_key, "")
        self.assertEqual(self.storage.objects, {})

    def test_publication_failure_rolls_back_and_discards_uploaded_object(self):
        export = self.export()
        with patch.object(
            ExportRequest, "mark_ready", side_effect=RuntimeError("database")
        ):
            with self.assertRaises(RuntimeError):
                ExportService.build(export.pk)
        export.refresh_from_db()
        self.assertEqual(export.status, ExportRequest.Status.PENDING)
        self.assertEqual(self.storage.objects, {})
        self.assertEqual(len(self.storage.deleted), 1)

    def test_failed_export_is_not_overwritten_when_it_also_expires_during_build(self):
        export = self.export()
        store = ExportStorageService.store

        def upload(user, current):
            result = store(user, current)
            ExportService.fail_build(current.pk, "original failure")
            ExportRequest.objects.filter(pk=current.pk).update(
                expires_at=timezone.now() - timedelta(seconds=1)
            )
            return result

        with patch.object(ExportStorageService, "store", side_effect=upload):
            self.assertEqual(ExportService.build(export.pk), {"status": "failed"})
        export.refresh_from_db()
        self.assertEqual(export.error, "original failure")
        self.assertEqual(self.storage.objects, {})

    def test_losing_upload_cleanup_is_queued_when_storage_is_down(self):
        export = self.export()
        with (
            patch.object(
                ExportRequest, "mark_ready", side_effect=RuntimeError("database")
            ),
            patch.object(self.storage, "delete", side_effect=OSError("storage")),
            patch("apps.gdpr.tasks.delete_export_object.delay") as delay,
        ):
            with self.assertRaises(RuntimeError):
                ExportService.build(export.pk)
        key = next(iter(self.storage.objects))
        delay.assert_called_once_with(key)
        delete_export_object(key)
        self.assertEqual(self.storage.objects, {})

    def test_terminal_build_failure_does_not_overwrite_ready_or_failed_exports(self):
        ready = self.ready_export()
        failed = self.export(status="failed", error="original failure")
        for export in (ready, failed):
            with self.subTest(status=export.status):
                ExportService.fail_build(export.pk, "new failure")
                export.refresh_from_db()
                self.assertEqual(
                    export.error, "original failure" if export == failed else ""
                )
        self.assertIn(ready.storage_key, self.storage.objects)
        self.assertFalse(self.events(EventType.EXPORT_BUILD_FAILED).exists())

    def test_task_retry_backoff_and_limits_are_preserved(self):
        self.assertEqual(build_export.time_limit, 900)
        self.assertEqual(build_export.soft_time_limit, 840)
        for task, method, args in (
            (build_export, "build", ("export-id",)),
            (send_export_link_email, "send_link", ("export-id", 60)),
            (delete_export_object, "delete", ("storage-key",)),
        ):
            service = ExportStorageService if method == "delete" else ExportService
            self.assertEqual(task.max_retries, 3)
            for retries in range(3):
                with (
                    self.subTest(task=task.name, retries=retries),
                    patch.object(
                        service, method, side_effect=ExportUnavailable()
                    ) as operation,
                    patch.object(task, "retry", side_effect=Retry()) as retry,
                ):
                    task.push_request(retries=retries)
                    try:
                        with self.assertRaises(Retry):
                            task.run(*args)
                    finally:
                        task.pop_request()
                    operation.assert_called_once_with(*args)
                    self.assertEqual(
                        retry.call_args.kwargs["countdown"], 30 * 2**retries
                    )


class ExportStorageTests(SimpleTestCase):
    def test_signing_client_is_closed_on_success_and_failure(self):
        storage = FakeExportStorage()
        for error in (
            None,
            EndpointConnectionError(endpoint_url="http://storage.internal"),
        ):
            client = Mock()
            client.generate_presigned_url.side_effect = error
            with (
                self.subTest(error=error),
                patch(
                    "apps.gdpr.services.exporter.get_gdpr_exports_storage",
                    return_value=storage,
                ),
                patch("apps.gdpr.services.exporter.boto3.client", return_value=client),
            ):
                if error is None:
                    ExportStorageService.presigned_url("archive.json.gz", 60)
                else:
                    with self.assertRaises(ExportUnavailable):
                        ExportStorageService.presigned_url("archive.json.gz", 60)
            client.close.assert_called_once()

    def test_cleanup_logs_recoverable_key_if_storage_and_broker_both_fail(self):
        with (
            patch.object(
                ExportStorageService, "delete", side_effect=ExportUnavailable()
            ),
            patch(
                "apps.gdpr.tasks.delete_export_object.delay",
                side_effect=ConnectionError,
            ),
            patch("apps.gdpr.services.exporter.logger") as logger,
        ):
            ExportStorageService.discard("private/archive.json.gz")
        self.assertEqual(
            logger.error.call_args.kwargs["extra"]["export.storage_key"],
            "private/archive.json.gz",
        )


class ExportSchemaTests(SimpleTestCase):
    def test_all_six_operations_have_bodyless_inputs_and_accurate_response_contracts(
        self,
    ):
        diagnostics = StringIO()
        with redirect_stderr(diagnostics):
            schema = SchemaGenerator(
                patterns=[path("api/v1/gdpr/", include("apps.gdpr.urls"))]
            ).get_schema(request=None, public=True)
        self.assertEqual(diagnostics.getvalue(), "")
        validate_schema(schema)
        paths = schema["paths"]
        self.assertEqual(len(paths), 5)
        self.assertEqual(sum(len(methods) for methods in paths.values()), 6)
        for route, methods in paths.items():
            for method, operation in methods.items():
                with self.subTest(route=route, method=method):
                    self.assertTrue(operation["summary"])
                    self.assertEqual(operation["tags"], ["GDPR data export"])
                    self.assertNotIn({}, operation["security"])
                    self.assertNotIn("requestBody", operation)
                    self.assertIn("401", operation["responses"])
                    if method in ("post", "delete"):
                        self.assertIn("403", operation["responses"])
                        self.assertIn("503", operation["responses"])
                    if "{id}" in route:
                        parameter = next(
                            p for p in operation["parameters"] if p["in"] == "path"
                        )
                        self.assertEqual(parameter["name"], "id")
                        self.assertEqual(
                            parameter["schema"], {"type": "string", "format": "uuid"}
                        )
                        self.assertTrue(parameter["required"])
                    for code, response in operation["responses"].items():
                        if code == "204":
                            self.assertNotIn("content", response)
                        elif code == "200" and route.endswith("/download/"):
                            self.assertEqual(
                                response["content"],
                                {
                                    "application/gzip": {
                                        "schema": {"type": "string", "format": "binary"}
                                    }
                                },
                            )
                        else:
                            self.assertEqual(
                                set(response["content"]), {"application/json"}
                            )
        components = schema["components"]["schemas"]
        for name in (
            "GdprExportResponse",
            "GdprExportListResponse",
            "GdprExportMessageResponse",
            "GdprExportLinkResponse",
            "GdprExportErrorResponse",
        ):
            self.assertEqual(
                set(components[name]["properties"]),
                {"success", "status_code", "message", "data", "errors", "meta"},
            )
        metadata = components["ExportRequest"]["properties"]
        self.assertNotIn("storage_key", metadata)
        self.assertNotIn("error", metadata)
        self.assertEqual(metadata["id"]["format"], "uuid")
        link = components["ExportLinkResponse"]
        self.assertNotIn("expires_in", link.get("required", []))
        self.assertEqual(link["properties"]["expires_in"]["minimum"], 1)
        download = paths["/api/v1/gdpr/{id}/download/"]["get"]
        self.assertEqual(
            set(download["responses"]),
            {"200", "202", "401", "404", "409", "410", "503", "500"},
        )


@override_settings(CACHES=CACHES)
class ExportConcurrencyTests(ExportFixtures, APITransactionTestCase):
    def run_concurrently(self, operations):
        barrier = threading.Barrier(len(operations))

        def worker(operation):
            try:
                barrier.wait(timeout=10)
                return operation()
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=len(operations)) as pool:
            futures = [pool.submit(worker, operation) for operation in operations]
            return [future.result(timeout=20) for future in futures]

    @skipUnlessDBFeature("has_select_for_update")
    def test_simultaneous_requests_create_one_pending_export_and_one_job(self):
        with patch("apps.gdpr.tasks.build_export.delay") as delay:
            results = self.run_concurrently(
                [lambda: ExportService.request_export(self.user) for _ in range(2)]
            )
        self.assertEqual(results[0].pk, results[1].pk)
        self.assertEqual(ExportRequest.objects.filter(user=self.user).count(), 1)
        self.assertEqual(self.events(EventType.EXPORT_REQUESTED).count(), 1)
        delay.assert_called_once_with(str(results[0].pk))

    @skipUnlessDBFeature("has_select_for_update")
    def test_duplicate_workers_publish_one_object_and_discard_the_loser(self):
        export = self.export()
        uploaded = threading.Barrier(2)
        store = ExportStorageService.store

        def upload(user, current):
            self.assertFalse(connection.in_atomic_block)
            result = store(user, current)
            uploaded.wait(timeout=10)
            return result

        with patch.object(ExportStorageService, "store", side_effect=upload):
            results = self.run_concurrently(
                [lambda: ExportService.build(export.pk) for _ in range(2)]
            )
        self.assertCountEqual(
            [result["status"] for result in results], ["ready", "already_ready"]
        )
        export.refresh_from_db()
        self.assertEqual(export.status, ExportRequest.Status.READY)
        self.assertEqual(set(self.storage.objects), {export.storage_key})
        self.assertEqual(len(self.storage.deleted), 1)
        self.assertNotIn(export.storage_key, self.storage.deleted)

    @skipUnlessDBFeature("has_select_for_update")
    def test_revoke_completes_while_worker_is_uploading(self):
        export = self.export()
        uploaded = threading.Event()
        revoked = threading.Event()
        store = ExportStorageService.store

        def upload(user, current):
            result = store(user, current)
            uploaded.set()
            if not revoked.wait(timeout=10):
                raise TimeoutError("revocation did not finish during upload")
            return result

        def revoke():
            if not uploaded.wait(timeout=10):
                raise TimeoutError("upload did not start")
            try:
                ExportService.revoke(self.user, export.pk)
            finally:
                revoked.set()

        with patch.object(ExportStorageService, "store", side_effect=upload):
            results = self.run_concurrently(
                [lambda: ExportService.build(export.pk), revoke]
            )
        self.assertIn({"status": "missing"}, results)
        self.assertFalse(ExportRequest.objects.filter(pk=export.pk).exists())
        self.assertEqual(self.storage.objects, {})
