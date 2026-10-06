import uuid

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient, APITestCase
from rest_framework_simplejwt.tokens import AccessToken

from apps.chat.services import ChatService, PresenceService
from apps.social.services.block import BlockService

User = get_user_model()


class ChatAPITests(APITestCase):
    def setUp(self):
        cache.clear()
        self.alice = User.objects.create_user(
            username="alice", password="testpassword123"
        )
        self.bob = User.objects.create_user(username="bob", password="testpassword123")
        self.carl = User.objects.create_user(
            username="carl", password="testpassword123"
        )
        self.client = APIClient()
        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(self.alice)}"
        )

    def _auth_as(self, user):
        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(user)}"
        )

    def test_create_direct(self):
        url = reverse("chat:create-direct")
        res = self.client.post(url, {"user_id": self.bob.id}, format="json")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res.data["kind"], "direct")
        self.assertEqual(len(res.data["members"]), 2)

        # Idempotent: second call returns the same conversation.
        res2 = self.client.post(url, {"user_id": self.bob.id}, format="json")
        self.assertEqual(res2.status_code, status.HTTP_200_OK)
        self.assertEqual(res2.data["id"], res.data["id"])

    def test_create_direct_self_and_missing(self):
        url = reverse("chat:create-direct")
        res = self.client.post(url, {"user_id": self.alice.id}, format="json")
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

        res = self.client.post(url, {"user_id": str(uuid.uuid4())}, format="json")
        self.assertEqual(res.status_code, status.HTTP_404_NOT_FOUND)

    def test_create_direct_blocked(self):
        BlockService.block(self.alice, self.bob)
        url = reverse("chat:create-direct")
        res = self.client.post(url, {"user_id": self.bob.id}, format="json")
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_create_group(self):
        url = reverse("chat:create-group")
        res = self.client.post(
            url, {"name": "Fans", "member_ids": [self.bob.id, self.carl.id]},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res.data["kind"], "group")
        self.assertEqual(len(res.data["members"]), 3)

        bad = self.client.post(
            url, {"name": "  ", "member_ids": [self.bob.id]}, format="json"
        )
        self.assertEqual(bad.status_code, status.HTTP_400_BAD_REQUEST)

    def test_list_conversations(self):
        conv, _ = ChatService.create_direct(self.alice, self.bob)
        ChatService.send_message(self.bob, conv.id, "hey alice")

        res = self.client.get(reverse("chat:list-conversations"))
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data["count"], 1)
        item = res.data["results"][0]
        self.assertEqual(item["last_message"]["body"], "hey alice")
        self.assertEqual(item["unread_count"], 1)

    def test_message_history_and_marks_read(self):
        conv, _ = ChatService.create_direct(self.alice, self.bob)
        ChatService.send_message(self.bob, conv.id, "one")
        ChatService.send_message(self.bob, conv.id, "two")

        url = reverse("chat:message-history", args=[conv.id])
        res = self.client.get(url)
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data["count"], 2)
        self.assertEqual(res.data["results"][0]["body"], "two")

        # Reading marked them read.
        detail = ChatService.conversation_detail(conv, self.alice)
        self.assertEqual(detail["unread_count"], 0)

    def test_message_history_forbidden(self):
        conv, _ = ChatService.create_direct(self.alice, self.bob)
        self._auth_as(self.carl)
        res = self.client.get(reverse("chat:message-history", args=[conv.id]))
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

        res = self.client.get(reverse("chat:message-history", args=[999999]))
        self.assertEqual(res.status_code, status.HTTP_404_NOT_FOUND)

    def test_message_history_pagination_validation(self):
        conv, _ = ChatService.create_direct(self.alice, self.bob)
        url = reverse("chat:message-history", args=[conv.id])
        res = self.client.get(url + "?limit=500")
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        res = self.client.get(url + "?limit=abc")
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_presence_online_endpoint(self):
        PresenceService.connect(self.alice)
        url = reverse("chat:presence-online") + f"?ids={self.alice.id},{self.bob.id}"
        res = self.client.get(url)
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        by_id = {r["user_id"]: r["online"] for r in res.data["results"]}
        self.assertEqual(
            by_id, {str(self.alice.id): True, str(self.bob.id): False}
        )

        bad = self.client.get(reverse("chat:presence-online") + "?ids=a,b")
        self.assertEqual(bad.status_code, status.HTTP_400_BAD_REQUEST)

    def test_unauthenticated(self):
        self.client.credentials()
        self.assertEqual(
            self.client.get(reverse("chat:list-conversations")).status_code,
            status.HTTP_401_UNAUTHORIZED,
        )
        self.assertEqual(
            self.client.get(reverse("chat:presence-online")).status_code,
            status.HTTP_401_UNAUTHORIZED,
        )


class ChatMiddlewareTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user(
            username="miduser", password="testpassword123"
        )

    def test_extract_token_from_cookie(self):
        from dj_rest_auth.app_settings import api_settings

        from apps.chat.middleware import extract_ws_token

        token = str(AccessToken.for_user(self.user))
        name = api_settings.JWT_AUTH_COOKIE

        def scope(cookie):
            headers = []
            if cookie is not None:
                headers.append((b"cookie", cookie.encode()))
            return {"headers": headers}

        self.assertEqual(extract_ws_token(scope(f"{name}={token}")), token)
        self.assertIsNone(extract_ws_token(scope(None)))
        self.assertIsNone(extract_ws_token({"headers": []}))
        # Wrong cookie name, empty value, and garbage jars all read as anonymous.
        self.assertIsNone(extract_ws_token(scope(f"other={token}")))
        self.assertIsNone(extract_ws_token(scope(f"{name}=")))
        self.assertIsNone(extract_ws_token(scope("not a cookie header;;")))
        # Other cookies in the jar don't interfere.
        self.assertEqual(
            extract_ws_token(scope(f"csrftoken=abc; {name}={token}")), token
        )
