"""Tests for the GDPR data export.

The storage backend is faked so these assert behaviour without SeaweedFS. Two
things are deliberately *not* faked, because faking them would hide the bugs that
mattered most:

* ``presigned_download_url`` is exercised against the real signing path and the
  result is asserted to contain a signature. It returned an unsigned URL when
  custom_domain was set, which would have published every user's data.
* The bucket policy is not simulated -- anonymous access to the private prefix is
  asserted against a live bucket in the deployment checks instead.
"""

import gzip
import json
import uuid
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.contenttypes.models import ContentType
from django.core.cache import cache
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient, APITestCase

from allauth.account.models import EmailAddress
from allauth.socialaccount.models import SocialAccount
from apps.activity.models import Activity
from apps.chat.models import Conversation, ConversationParticipant, Message
from apps.gdpr.models import ExportRequest
from apps.gdpr.services.collector import collect_user_data
from apps.media.models import Media
from apps.notifications.models import Notification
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
        for target in (
            "apps.gdpr.services.exporter.get_gdpr_exports_storage",
            "apps.gdpr.views.get_gdpr_exports_storage",
        ):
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
        from apps.gdpr.services.exporter import store_export

        user = user or self.user
        request = ExportRequest.objects.create(
            user=user, expires_at=timezone.now() + timedelta(hours=1)
        )
        key, size = store_export(user, request)
        request.mark_ready(key, size)
        return request

    # --- requesting -----------------------------------------------------

    def test_post_creates_a_pending_export_and_queues_the_task(self):
        with patch("apps.gdpr.views.build_export.delay") as delay:
            response = self.client.post(self.url, {}, format="json")
        self.assertEqual(response.status_code, status.HTTP_202_ACCEPTED, response.data)
        self.assertEqual(response.data["status"], ExportRequest.Status.PENDING)
        self.assertEqual(ExportRequest.objects.filter(user=self.user).count(), 1)
        delay.assert_called_once()

    def test_second_request_while_pending_does_not_queue_a_duplicate(self):
        with patch("apps.gdpr.views.build_export.delay") as delay:
            self.client.post(self.url, {}, format="json")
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
        self.assertEqual(response.data[0]["id"], str(
            ExportRequest.objects.filter(user=self.user).first().pk
        ))

    def test_serialized_export_never_exposes_the_storage_key(self):
        export = self._ready_export()
        self.assertTrue(export.storage_key)
        body = str(self.client.get(self.url).data)
        self.assertNotIn(export.storage_key, body)
        self.assertNotIn("storage_key", body)

    # --- downloading ----------------------------------------------------

    def test_download_streams_the_archive(self):
        export = self._ready_export()
        response = self.client.get(
            reverse("gdpr-export-download", args=[export.pk])
        )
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
        from apps.gdpr.services.exporter import presigned_download_url

        export = self._ready_export()
        url = presigned_download_url(export.storage_key, 3600)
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

        from apps.gdpr.services.exporter import presigned_download_url

        export = self._ready_export()
        url = presigned_download_url(export.storage_key, 3600)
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
        with patch("apps.gdpr.views.send_export_link_email.delay") as delay:
            response = self.client.post(
                reverse("gdpr-export-link", args=[export.pk]), {}, format="json"
            )
        self.assertEqual(response.status_code, status.HTTP_202_ACCEPTED, response.data)
        self.assertNotIn("url", response.data)
        self.assertNotIn("warning", response.data)
        self.assertEqual(response.data["expires_in"], 3600)
        delay.assert_called_once_with(str(export.pk), 3600)

    def test_link_endpoint_409_without_account_email(self):
        """No address on file means nowhere to send the link."""
        user = User.objects.create_user(username="noemail", email="", password="p")
        self._login(user)
        export = self._ready_export(user=user)
        with patch("apps.gdpr.views.send_export_link_email.delay") as delay:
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
            "apps.gdpr.tasks.send_mail",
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
        self.storage = FakeExportStorage()
        self.client = APIClient()
        self.user = self._make_user("auditor")
        self._login(self.user)
        for target in (
            "apps.gdpr.services.exporter.get_gdpr_exports_storage",
            "apps.gdpr.views.get_gdpr_exports_storage",
        ):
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

        with patch("apps.gdpr.views.build_export.delay"):
            response = self.client.post(
                reverse("gdpr-export-collection"), {}, format="json"
            )
        self.assertEqual(response.status_code, status.HTTP_202_ACCEPTED)
        rows = self._events(EventType.EXPORT_REQUESTED)
        self.assertEqual(rows.count(), 1)
        self.assertEqual(rows.first().properties["export.id"], response.data["id"])

    def test_list_and_detail_log_nothing(self):
        from apps.gdpr.services.exporter import store_export

        request = ExportRequest.objects.create(
            user=self.user, expires_at=timezone.now() + timedelta(hours=1)
        )
        key, size = store_export(self.user, request)
        request.mark_ready(key, size)

        self.client.get(reverse("gdpr-export-collection"))
        self.client.get(reverse("gdpr-export-detail", args=[request.pk]))
        from apps.activity.models import Activity

        self.assertEqual(
            Activity.objects.filter(user=self.user).count(), 0
        )

    def test_download_logs_export_downloaded(self):
        from apps.activity.choices import EventType
        from apps.gdpr.services.exporter import store_export

        request = ExportRequest.objects.create(
            user=self.user, expires_at=timezone.now() + timedelta(hours=1)
        )
        key, size = store_export(self.user, request)
        request.mark_ready(key, size)

        response = self.client.get(
            reverse("gdpr-export-download", args=[request.pk])
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        rows = self._events(EventType.EXPORT_DOWNLOADED)
        self.assertEqual(rows.count(), 1)
        self.assertEqual(rows.first().properties["export.id"], str(request.pk))

    def test_link_request_logs_export_link_requested(self):
        from apps.activity.choices import EventType
        from apps.gdpr.services.exporter import store_export

        request = ExportRequest.objects.create(
            user=self.user, expires_at=timezone.now() + timedelta(hours=1)
        )
        key, size = store_export(self.user, request)
        request.mark_ready(key, size)

        with patch("apps.gdpr.views.send_export_link_email.delay"):
            response = self.client.post(
                reverse("gdpr-export-link", args=[request.pk]), {}, format="json"
            )
        self.assertEqual(response.status_code, status.HTTP_202_ACCEPTED)
        rows = self._events(EventType.EXPORT_LINK_REQUESTED)
        self.assertEqual(rows.count(), 1)
        self.assertEqual(rows.first().properties["export.id"], str(request.pk))

    def test_revoke_logs_export_revoked(self):
        from apps.activity.choices import EventType
        from apps.gdpr.services.exporter import store_export

        request = ExportRequest.objects.create(
            user=self.user, expires_at=timezone.now() + timedelta(hours=1)
        )
        key, size = store_export(self.user, request)
        request.mark_ready(key, size)

        response = self.client.delete(
            reverse("gdpr-export-revoke", args=[request.pk])
        )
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
            patch(
                "apps.gdpr.tasks.store_export", side_effect=RuntimeError("disk gone")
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
                "apps.gdpr.tasks.send_mail",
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
        data = collect_user_data(self.user)["profile"]
        self.assertNotIn("password", data)
        self.assertIn("username", data)

    def test_profile_includes_the_identifying_fields(self):
        data = collect_user_data(self.user)["profile"]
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
        data = collect_user_data(self.user)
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
        data = collect_user_data(self.user)
        rendered = json.dumps(data)
        self.assertNotIn("secret", rendered)
        self.assertEqual(data["two_factor_devices"][0]["name"], "Phone")

    def test_only_own_messages_are_included(self):
        conversation = Conversation.objects.create(created_by=self.user, name="dm")
        ConversationParticipant.objects.create(user=self.user, conversation=conversation)
        ConversationParticipant.objects.create(user=self.other, conversation=conversation)
        Message.objects.create(sender=self.user, conversation=conversation, body="mine")
        Message.objects.create(sender=self.other, conversation=conversation, body="theirs")

        data = collect_user_data(self.user)["messages"]
        self.assertEqual(len(data), 1)
        bodies = [m["body"] for m in data[0]["messages"]]
        self.assertEqual(bodies, ["mine"])
        self.assertNotIn("theirs", json.dumps(data))

    def test_messages_from_deleted_senders_are_excluded(self):
        """sender is SET_NULL, so a departed member's messages have no owner."""
        conversation = Conversation.objects.create(created_by=self.user, name="dm")
        ConversationParticipant.objects.create(user=self.user, conversation=conversation)
        Message.objects.create(sender=None, conversation=conversation, body="orphan")
        data = collect_user_data(self.user)["messages"]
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
        posts = collect_user_data(self.user)["posts"]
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
        posts = collect_user_data(self.user)["posts"]
        self.assertEqual(posts[0]["body"], "public text")

    def test_block_reason_about_another_person_is_not_exported(self):
        Block.objects.create(
            blocker=self.user, blocked=self.other, reason="note about them"
        )
        data = collect_user_data(self.user)["connections"]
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
        notifications = collect_user_data(self.user)["notifications"]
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
        watchlists = collect_user_data(subject)["watchlists"]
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
        activity = collect_user_data(self.user)["activity"]
        self.assertEqual(len(activity), 1)
        self.assertEqual(activity[0]["type"], "page_view")

    def test_follows_and_reactions_are_included(self):
        Follow.objects.create(follower=self.user, following=self.other)
        Reaction.objects.create(user=self.user, kind="like", media=self.media)
        post = Post.objects.create(
            author=self.other, media=self.media, title="t", body="b", path="d", depth=0
        )
        PostVote.objects.create(user=self.user, post=post, value=1)
        data = collect_user_data(self.user)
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
        rendered = json.dumps(collect_user_data(self.user))
        self.assertNotIn("ai_gateway", rendered)
        self.assertNotIn("Interaction", rendered)

    def test_archive_is_gzipped_json_with_a_manifest(self):
        from apps.gdpr.services.exporter import build_archive

        body = build_archive(self.user)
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
        conversation = Conversation.objects.create(
            created_by=self.user, name="dm"
        )
        ConversationParticipant.objects.create(
            user=self.user, conversation=conversation
        )
        Message.objects.create(
            sender=self.user, conversation=conversation, body="mine"
        )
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
        keys(collect_user_data(self.user), found)
        leaked = found & internal_names
        self.assertEqual(leaked, set(), f"internal names in export keys: {leaked}")

    def test_public_section_names_are_stable(self):
        """Pin the renamed schema so a future change is deliberate, not drift."""
        data = collect_user_data(self.user)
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