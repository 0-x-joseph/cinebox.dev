"""
Tests for the notifications app.

These tests describe the *intended* behavior of the app, not its current
implementation. They are written against the public API contract we want:

Service `notify(recipient, actor, event_type, target)`:
  - creates a Notification linked to the given target,
  - returns the created Notification object,
  - returns None (and creates nothing) when actor == recipient.

GET  /api/v1/notifications/<username>/
  - returns the authenticated user's own notifications,
  - ordered newest-first, paginated (20 per page),
  - each item exposes: id, actor_username, event_type_label, target_url, read, timestamp.

POST /api/v1/notifications/toggle-read/
  - toggles the `read` flag of the given notification (read -> unread and vice versa),
  - only the recipient may toggle their own notifications.

Any failure of these tests against the current code points to a bug.
"""

from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from django.core.cache import cache
from rest_framework import status
from rest_framework.test import APIClient, APITestCase
from rest_framework_simplejwt.tokens import AccessToken

from apps.activity.choices import EventType
from apps.notifications.models import Notification
from apps.notifications.services import notify

User = get_user_model()


class AuthMixin:
    def _auth(self, user):
        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(user)}"
        )


class NotifyServiceTests(AuthMixin, APITestCase):
    def setUp(self):
        self.client = APIClient()
        self.recipient = User.objects.create_user(username="alice", password="pw12345")
        self.actor = User.objects.create_user(username="bob", password="pw12345")
        cache.clear()

    def test_notify_creates_a_notification(self):
        notif = notify(
            recipient=self.recipient,
            actor=self.actor,
            event_type=EventType.FOLLOWED_USER,
            target=self.actor,
        )
        self.assertIsNotNone(notif)
        self.assertEqual(Notification.objects.count(), 1)

    def test_notify_sets_recipient_actor_event_type_and_target(self):
        notify(
            recipient=self.recipient,
            actor=self.actor,
            event_type=EventType.FOLLOWED_USER,
            target=self.actor,
        )
        n = Notification.objects.get()
        self.assertEqual(n.recipient, self.recipient)
        self.assertEqual(n.actor, self.actor)
        self.assertEqual(n.event_type, EventType.FOLLOWED_USER)
        self.assertEqual(n.target, self.actor)

    def test_notify_suppresses_self_notification(self):
        notif = notify(
            recipient=self.actor,
            actor=self.actor,
            event_type=EventType.FOLLOWED_USER,
            target=self.actor,
        )
        self.assertIsNone(notif)
        self.assertEqual(Notification.objects.count(), 0)


class NotificationModelTests(AuthMixin, APITestCase):
    def setUp(self):
        self.client = APIClient()
        self.recipient = User.objects.create_user(username="alice", password="pw12345")
        self.actor = User.objects.create_user(username="bob", password="pw12345")
        cache.clear()

    def _make(self):
        return Notification.objects.create(
            recipient=self.recipient,
            actor=self.actor,
            event_type=EventType.FOLLOWED_USER,
            target=self.actor,
        )

    # def test_get_target_url_points_at_the_target(self):
    #     n = self._make()
    #     url = n.get_target_url()
    #     self.assertIsInstance(url, str)
    #     self.assertIn(self.actor.username, url)


class GetNotificationsAPITests(AuthMixin, APITestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(username="alice", password="pw12345")
        self.other_user = User.objects.create_user(username="bob", password="pw12345")
        self._auth(self.user)
        self.url = reverse("get-notifications", args=["alice"])
        cache.clear()

    def _make(
        self, recipient=None, actor=None, event_type=EventType.FOLLOWED_USER, read=False
    ):
        return Notification.objects.create(
            recipient=recipient or self.user,
            actor=actor or self.other_user,
            event_type=event_type,
            target=actor or self.other_user,
            read=read,
        )

    def test_returns_own_notifications(self):
        self._make()
        res = self.client.get(self.url)
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(len(res.data["results"]), 1)

    def test_returns_empty_list_when_no_notifications(self):
        res = self.client.get(self.url)
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data["results"], [])
        self.assertEqual(res.data["count"], 0)

    def test_orders_newest_first(self):
        older = self._make()
        newer = self._make(event_type=EventType.POST_CREATED)
        Notification.objects.filter(pk=older.pk).update(
            timestamp=timezone.now() - timedelta(days=1)
        )
        res = self.client.get(self.url)
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual([n["id"] for n in res.data["results"]], [newer.id, older.id])

    def test_is_paginated(self):
        for _ in range(25):
            self._make()
        res = self.client.get(self.url)
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data["count"], 25)
        self.assertEqual(len(res.data["results"]), 20)
        self.assertIn("next", res.data)
        self.assertIn("previous", res.data)

    def test_payload_contains_expected_fields(self):
        notif = self._make()
        res = self.client.get(self.url)
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        item = res.data["results"][0]
        self.assertEqual(item["id"], notif.id)
        self.assertEqual(item["actor_username"], self.other_user.username)
        self.assertEqual(item["event_type_label"], EventType.FOLLOWED_USER.label)
        self.assertIsNotNone(item["target_url"])
        self.assertIn("read", item)
        self.assertIsNotNone(item["timestamp"])

    def test_cannot_read_another_users_notifications(self):
        self._make(recipient=self.other_user)
        res = self.client.get(reverse("get-notifications", args=["bob"]))
        self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_requires_authentication(self):
        self.client.credentials()
        res = self.client.get(self.url)
        self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_unknown_user_returns_404(self):
        res = self.client.get(reverse("get-notifications", args=["ghost"]))
        self.assertEqual(res.status_code, status.HTTP_404_NOT_FOUND)


class ToggleReadAPITests(AuthMixin, APITestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(username="alice", password="pw12345")
        self.other_user = User.objects.create_user(username="bob", password="pw12345")
        self._auth(self.user)
        self.url = reverse("toggle-read")
        cache.clear()

    def _make(self, recipient=None, read=False):
        return Notification.objects.create(
            recipient=recipient or self.user,
            actor=self.other_user,
            event_type=EventType.FOLLOWED_USER,
            target=self.other_user,
            read=read,
        )

    def test_marks_unread_notification_as_read(self):
        notif = self._make(read=False)
        res = self.client.post(self.url, {"id": notif.id}, format="json")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        notif.refresh_from_db()
        self.assertTrue(notif.read)

    def test_marks_read_notification_as_unread(self):
        notif = self._make(read=True)
        res = self.client.post(self.url, {"id": notif.id}, format="json")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        notif.refresh_from_db()
        self.assertFalse(notif.read)

    def test_cannot_toggle_another_users_notification(self):
        notif = self._make(recipient=self.other_user)
        res = self.client.post(self.url, {"id": notif.id}, format="json")
        self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_unknown_notification_returns_404(self):
        res = self.client.post(self.url, {"id": 9999}, format="json")
        self.assertEqual(res.status_code, status.HTTP_404_NOT_FOUND)

    def test_missing_id_returns_400(self):
        res = self.client.post(self.url, {}, format="json")
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_requires_authentication(self):
        self.client.credentials()
        notif = self._make()
        res = self.client.post(self.url, {"id": notif.id}, format="json")
        self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)


@override_settings(
    CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
)
class NotificationCacheTests(AuthMixin, APITestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.user = User.objects.create_user(username="alice", password="pw12345")
        self.other_user = User.objects.create_user(username="bob", password="pw12345")
        self._auth(self.user)
        self.url = reverse("get-notifications", args=["alice"])
        self.toggle_url = reverse("toggle-read")

    def _make(self, read=False):
        return Notification.objects.create(
            recipient=self.user,
            actor=self.other_user,
            event_type=EventType.FOLLOWED_USER,
            target=self.other_user,
            read=read,
        )

    def test_list_serves_stale_until_write_invalidates(self):
        first = self.client.get(self.url)
        self.assertEqual(len(first.data["results"]), 0)
        self._make()
        second = self.client.get(self.url)
        self.assertEqual(len(second.data["results"]), 0)

    def test_toggle_read_invalidates_list(self):
        notif = self._make()
        self.client.get(self.url)
        self.client.post(self.toggle_url, {"id": notif.id}, format="json")
        res = self.client.get(self.url)
        self.assertTrue(res.data["results"][0]["read"])

    def test_notify_invalidates_recipient_list(self):
        self.client.get(self.url)
        notify(
            recipient=self.user,
            actor=self.other_user,
            event_type=EventType.FOLLOWED_USER,
            target=self.other_user,
        )
        res = self.client.get(self.url)
        self.assertEqual(len(res.data["results"]), 1)

    def test_cache_failure_falls_back_to_database(self):
        self._make()
        with patch("core.cache.cache") as mock_cache:
            mock_cache.get.side_effect = Exception("redis down")
            mock_cache.set.side_effect = Exception("redis down")
            res = self.client.get(self.url)
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(len(res.data["results"]), 1)
