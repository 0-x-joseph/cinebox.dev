import contextvars
import os
import pickle
import threading
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from datetime import timedelta
from multiprocessing.reduction import ForkingPickler
from threading import Barrier, Event, RLock
from types import SimpleNamespace
from unittest import skipUnless
from unittest.mock import AsyncMock, patch
from urllib.parse import urlsplit, urlunsplit

from asgiref.sync import sync_to_async
from channels.layers import get_channel_layer
from channels.testing import WebsocketCommunicator as _BaseCommunicator
from django.conf import settings
from django.contrib.admin.sites import AdminSite
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db import connection, connections, transaction
from django.test import SimpleTestCase, TestCase, TransactionTestCase, override_settings
from django.test.testcases import skipUnlessDBFeature
from django.urls import include, path, reverse
from django.utils import timezone
from drf_spectacular.generators import SchemaGenerator
from drf_spectacular.validation import validate_schema
from redis import Redis
from redis.exceptions import ConnectionError as RedisConnectionError
from rest_framework import status
from rest_framework.test import APIClient, APITestCase
from rest_framework_simplejwt.tokens import AccessToken

from apps.chat.admin import MessageAdmin
from apps.chat.exceptions import (
    BlockedUserError,
    ConversationNotFound,
    InvalidConversationError,
    InvalidMessageError,
    NotParticipantError,
)
from apps.chat.managers import (
    ConversationQuerySet,
    MessageQuerySet,
    ParticipantQuerySet,
)
from apps.chat.models import Conversation, ConversationParticipant, Message
from apps.chat.services import (
    CACHE_PREFIX,
    ChatService,
    ConversationAccessService,
    PresenceService,
)
from apps.social.models import Block
from apps.social.services.block import BlockService
from apps.social.services.common import lock_user_pair
from core.asgi import application
from core.cache import namespace_key

User = get_user_model()

# Shared test helpers


class PresenceRedisFake:
    def __init__(self):
        self.sets = {}
        self.lock = RLock()

    def sadd(self, key, connection):
        with self.lock:
            members = self.sets.setdefault(key, set())
            added = connection not in members
            members.add(connection)
            return int(added)

    def srem(self, key, connection):
        with self.lock:
            members = self.sets.get(key, set())
            removed = connection in members
            members.discard(connection)
            if not members:
                self.sets.pop(key, None)
            return int(removed)

    def scard(self, key):
        with self.lock:
            return len(self.sets.get(key, set()))

    def delete(self, key):
        with self.lock:
            return int(self.sets.pop(key, None) is not None)

    def pipeline(self, transaction=True):
        return PresencePipelineFake(self, transaction)


class PresencePipelineFake:
    def __init__(self, client, transaction):
        self.client = client
        self.transaction = transaction
        self.commands = []

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.commands.clear()

    def sadd(self, *args):
        self.commands.append(("sadd", args))
        return self

    def srem(self, *args):
        self.commands.append(("srem", args))
        return self

    def scard(self, *args):
        self.commands.append(("scard", args))
        return self

    def execute(self):
        with self.client.lock if self.transaction else nullcontext():
            commands, self.commands = self.commands, []
            return [getattr(self.client, name)(*args) for name, args in commands]


def install_presence_store(testcase):
    client = PresenceRedisFake()
    patcher = patch.object(PresenceService, "_client", return_value=client)
    patcher.start()
    testcase.addCleanup(patcher.stop)
    return client


class ChatFixtures:
    def setUp(self):
        super().setUp()
        cache.clear()
        self.addCleanup(cache.clear)
        self.alice = User.objects.create_user(username="chat_query_alice")
        self.bob = User.objects.create_user(username="chat_query_bob")
        self.carl = User.objects.create_user(username="chat_query_carl")
        self.conv, _ = ChatService.create_direct(self.alice, self.bob)


# HTTP API, cookie parsing, and schema


class ChatAPITests(APITestCase):
    def setUp(self):
        install_presence_store(self)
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
            url,
            {"name": "Fans", "member_ids": [self.bob.id, self.carl.id]},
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
        cases = (
            ({"limit": "abc"}, "limit and offset must be integers."),
            ({"limit": "bad", "offset": -1}, "limit and offset must be integers."),
            ({"limit": 0}, "limit must be between 1 and 100."),
            ({"limit": 101}, "limit must be between 1 and 100."),
            ({"limit": 500}, "limit must be between 1 and 100."),
            ({"limit": "1.0"}, "limit and offset must be integers."),
            ({"offset": -1}, "offset must be >= 0."),
        )
        for params, detail in cases:
            with self.subTest(params=params):
                response = self.client.get(url, params)
                self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
                self.assertEqual(response.data, {"error": detail})

    def test_presence_online_endpoint(self):
        PresenceService.connect(self.alice, "api-test")
        url = reverse("chat:presence-online")
        ids = [
            str(self.bob.pk),
            str(self.alice.pk),
            str(self.alice.pk),
            str(uuid.uuid4()),
        ]
        res = self.client.get(url, {"ids": ",".join(ids)})
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(
            res.data["results"],
            [{"user_id": uid, "online": uid == str(self.alice.pk)} for uid in ids],
        )
        for value in ("", ", ,"):
            with self.subTest(empty=value):
                self.assertEqual(
                    self.client.get(url, {"ids": value}).data, {"results": []}
                )
        cases = (
            ("a,b", "ids must be a comma-separated list of user UUIDs."),
            (
                ",".join([str(self.alice.pk)] * 201),
                "Cannot check more than 200 users at once.",
            ),
        )
        for value, detail in cases:
            with self.subTest(ids=value):
                response = self.client.get(url, {"ids": value})
                self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
                self.assertEqual(response.data, {"error": detail})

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


class ChatMiddlewareTests(SimpleTestCase):
    def test_extract_token_from_cookie(self):
        from dj_rest_auth.app_settings import api_settings

        from apps.chat.middleware import extract_ws_token

        token = "header.payload.signature"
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


class ChatSchemaTests(SimpleTestCase):
    def test_http_schema_has_five_operations_and_presence_result_wrapper(self):
        schema = SchemaGenerator(
            patterns=[path("chat/", include("apps.chat.urls"))]
        ).get_schema(public=True)
        validate_schema(schema)
        self.assertEqual(len(schema["paths"]), 5)
        response = schema["paths"]["/chat/presence/online/"]["get"]["responses"]["200"][
            "content"
        ]["application/json"]["schema"]
        self.assertEqual(response["$ref"], "#/components/schemas/OnlineStatusResponse")


# Model querysets, caching, and concurrency


class ChatQuerySetTests(ChatFixtures, TestCase):
    def test_history_index_is_present_without_replacing_timestamp_index(self):
        with connection.cursor() as cursor:
            constraints = connection.introspection.get_constraints(
                cursor, Message._meta.db_table
            )
        self.assertEqual(
            constraints["chat_msg_conv_id_idx"]["columns"], ["conversation_id", "id"]
        )
        self.assertIn(
            ["conversation_id", "created_at"],
            [value["columns"] for value in constraints.values() if value.get("index")],
        )

    def test_managers_are_linked_lazy_and_chainable(self):
        with self.assertNumQueries(0):
            self.assertIsInstance(
                Conversation.objects.for_user(self.alice), ConversationQuerySet
            )
            self.assertIsInstance(
                Message.objects.for_conversation(self.conv.pk).newest(), MessageQuerySet
            )
            self.assertIsInstance(
                ConversationParticipant.objects.for_user(self.alice),
                ParticipantQuerySet,
            )

    def test_direct_lookup_requires_the_same_two_users(self):
        self.assertEqual(
            list(Conversation.objects.direct_between(self.bob, self.alice)), [self.conv]
        )
        ConversationParticipant.objects.create(conversation=self.conv, user=self.carl)
        another, created = ChatService.create_direct(self.bob, self.alice)
        self.assertTrue(created)
        self.assertNotEqual(another.pk, self.conv.pk)

    def test_history_is_uncached_even_when_written_outside_service(self):
        first = Message.objects.create(
            conversation=self.conv, sender=self.bob, body="First"
        )
        with patch("apps.chat.services.cached_namespace") as cached:
            items, total = ChatService.history(self.alice, self.conv.pk)
            self.assertEqual((items[0]["id"], total), (first.pk, 1))
            second = Message.objects.create(
                conversation=self.conv, sender=self.bob, body="Second"
            )
            items, total = ChatService.history(self.alice, self.conv.pk)
            self.assertEqual((items[0]["id"], total), (second.pk, 2))
            cached.assert_not_called()

    def test_history_orders_by_message_id_not_timestamp_and_keeps_service_clamping(
        self,
    ):
        first = Message.objects.create(
            conversation=self.conv, sender=self.bob, body="First"
        )
        second = Message.objects.create(
            conversation=self.conv, sender=self.bob, body="Second"
        )
        Message.objects.filter(pk=first.pk).update(
            created_at=timezone.now() + timedelta(days=1)
        )
        items, total = ChatService.history(self.alice, self.conv.pk, limit=0, offset=-2)
        self.assertEqual([row["id"] for row in items], [second.pk, first.pk])
        self.assertEqual(total, 2)

    def test_unread_annotations_correlate_each_user_and_conversation(self):
        group = ChatService.create_group(self.alice, "Group", [self.carl.pk])
        ChatService.send_message(self.bob, self.conv.pk, "One")
        ChatService.send_message(self.carl, group.pk, "Two")
        ChatService.send_message(self.carl, group.pk, "Three")
        rows = ConversationParticipant.objects.for_user(self.alice).with_unread_count()
        self.assertEqual(
            {row.conversation_id: row.unread_count for row in rows},
            {self.conv.pk: 1, group.pk: 2},
        )
        self.assertEqual(
            ChatService.conversation_detail(self.conv, self.bob)["unread_count"], 0
        )

    def test_sender_deletion_keeps_message_and_counts_it_unread(self):
        ChatService.send_message(self.bob, self.conv.pk, "Retained")
        self.bob.delete()
        detail = ChatService.conversation_detail(self.conv, self.alice)
        self.assertIsNone(detail["last_message"]["sender"])
        self.assertIsNone(detail["last_message"]["sender_username"])
        self.assertEqual(detail["unread_count"], 1)
        items, _ = ChatService.history(self.alice, self.conv.pk)
        self.assertIsNone(items[0]["sender"])

    def test_non_string_bodies_are_rejected_without_writes(self):
        for body in (1, False, ["message"], {"body": "message"}):
            with self.subTest(body=body), self.assertRaises(InvalidMessageError):
                ChatService.send_message(self.alice, self.conv.pk, body)
        self.assertFalse(Message.objects.exists())

    def test_read_markers_and_recency_never_move_backwards_on_send(self):
        future = timezone.now() + timedelta(days=1)
        ConversationParticipant.objects.for_conversation(self.conv.pk).for_user(
            self.alice
        ).update(last_read_at=future)
        Conversation.objects.filter(pk=self.conv.pk).update(updated_at=future)
        ChatService.send_message(self.alice, self.conv.pk, "Own message")
        self.assertEqual(
            ConversationParticipant.objects.for_conversation(self.conv.pk)
            .for_user(self.alice)
            .get()
            .last_read_at,
            future,
        )
        self.conv.refresh_from_db()
        self.assertEqual(self.conv.updated_at, future)

    def test_live_membership_and_block_checks_do_not_depend_on_cache(self):
        ConversationAccessService.participant_ids(self.conv)
        ConversationParticipant.objects.for_conversation(self.conv.pk).for_user(
            self.bob
        ).delete()
        with self.assertRaises(NotParticipantError):
            ChatService.history(self.bob, self.conv.pk)
        ConversationParticipant.objects.create(conversation=self.conv, user=self.bob)
        from apps.social.services.block import BlockService

        self.assertFalse(BlockService.is_blocked(self.alice, self.bob))
        Block.objects.create(blocker=self.bob, blocked=self.alice)
        with self.assertRaises(BlockedUserError):
            ChatService.send_message(self.alice, self.conv.pk, "Blocked")
        with self.assertRaises(BlockedUserError):
            ChatService.create_direct(self.alice, self.bob)


class ChatCacheTests(ChatFixtures, TransactionTestCase):
    def test_cold_and_warm_list_query_counts_remain_bounded(self):
        ChatService.send_message(self.bob, self.conv.pk, "Message")
        with self.assertNumQueries(4):
            self.assertEqual(len(ChatService.list_conversations(self.alice)), 1)
        with self.assertNumQueries(1):
            self.assertEqual(len(ChatService.list_conversations(self.alice)), 1)

    def test_list_invalidation_waits_for_commit_and_rollback_preserves_cache(self):
        ChatService.list_conversations(self.alice)
        key = namespace_key(CACHE_PREFIX, f"user:{self.alice.pk}:conversations")
        token = cache.get(key)
        with self.assertRaises(RuntimeError):
            with transaction.atomic():
                ChatService.send_message(self.bob, self.conv.pk, "Transient")
                self.assertEqual(cache.get(key), token)
                self.assertEqual(
                    ChatService.list_conversations(self.alice)[0]["last_message"][
                        "body"
                    ],
                    "Transient",
                )
                raise RuntimeError("rollback")
        self.assertEqual(cache.get(key), token)
        self.assertIsNone(ChatService.list_conversations(self.alice)[0]["last_message"])
        self.assertFalse(Message.objects.exists())

    def test_history_updates_read_markers_and_invalidates_only_readers_list(self):
        ChatService.send_message(self.bob, self.conv.pk, "Unread")
        self.assertEqual(
            ChatService.list_conversations(self.alice)[0]["unread_count"], 1
        )
        bob_key = namespace_key(CACHE_PREFIX, f"user:{self.bob.pk}:conversations")
        token = cache.get(bob_key)
        ChatService.history(self.alice, self.conv.pk)
        self.assertEqual(
            ChatService.list_conversations(self.alice)[0]["unread_count"], 0
        )
        self.assertEqual(cache.get(bob_key), token)

    def test_cache_failure_does_not_break_history_sending_or_lists(self):
        with (
            patch("core.cache.cache.get", side_effect=ConnectionError),
            patch("core.cache.cache.set", side_effect=ConnectionError),
        ):
            ChatService.send_message(self.bob, self.conv.pk, "Persisted")
            self.assertEqual(ChatService.history(self.alice, self.conv.pk)[1], 1)
            self.assertEqual(
                ChatService.list_conversations(self.alice)[0]["unread_count"], 0
            )

    def test_late_list_reader_cannot_refill_current_namespace(self):
        def stale_fill(key, timeout, loader):
            value = loader()
            ChatService.send_message(self.bob, self.conv.pk, "New")
            cache.set(key, value, timeout)
            return value

        with patch("core.cache.cached", side_effect=stale_fill):
            self.assertIsNone(
                ChatService.list_conversations(self.alice)[0]["last_message"]
            )
        self.assertEqual(
            ChatService.list_conversations(self.alice)[0]["last_message"]["body"], "New"
        )

    def test_membership_revocation_filters_warm_lists_even_if_invalidation_fails(self):
        ChatService.send_message(self.alice, self.conv.pk, "Private")
        ChatService.list_conversations(self.bob)
        with patch("core.cache.cache_set"):
            ConversationParticipant.objects.for_conversation(self.conv.pk).for_user(
                self.bob
            ).delete()
        self.assertEqual(ChatService.list_conversations(self.bob), [])

    def test_admin_message_mutations_and_sender_deletion_refresh_cached_lists(self):
        ChatService.list_conversations(self.alice)
        admin = MessageAdmin(Message, AdminSite())
        message = Message(conversation=self.conv, sender=self.bob, body="Admin")
        admin.save_model(None, message, None, False)
        self.assertEqual(
            ChatService.list_conversations(self.alice)[0]["last_message"]["body"],
            "Admin",
        )
        self.bob.delete()
        self.assertIsNone(
            ChatService.list_conversations(self.alice)[0]["last_message"]["sender"]
        )
        admin.delete_queryset(None, Message.objects.filter(pk=message.pk))
        self.assertIsNone(ChatService.list_conversations(self.alice)[0]["last_message"])

    def test_conversation_deletion_and_membership_move_invalidate_both_users(self):
        other = ChatService.create_group(self.alice, "Other", [self.carl.pk])
        ChatService.list_conversations(self.bob)
        part = (
            ConversationParticipant.objects.for_conversation(self.conv.pk)
            .for_user(self.bob)
            .get()
        )
        part.conversation = other
        part.save(update_fields=["conversation"])
        self.assertEqual(
            [row["id"] for row in ChatService.list_conversations(self.bob)], [other.pk]
        )
        other.delete()
        self.assertEqual(ChatService.list_conversations(self.bob), [])


class ChatConcurrencyTests(ChatFixtures, TransactionTestCase):
    @skipUnlessDBFeature("has_select_for_update")
    def test_committed_block_wins_against_queued_direct_creation_and_send(self):
        for operation in (
            lambda: ChatService.create_direct(self.alice, self.bob),
            lambda: ChatService.send_message(self.alice, self.conv.pk, "Denied"),
        ):
            Block.objects.all().delete()
            locked, reached_lock, release = Event(), Event(), Event()

            def blocker():
                try:
                    with transaction.atomic():
                        lock_user_pair(self.alice, self.bob)
                        Block.objects.create(blocker=self.bob, blocked=self.alice)
                        locked.set()
                        if not release.wait(10):
                            raise AssertionError("Block release timed out")
                finally:
                    connections.close_all()

            def writer():
                def capture(execute, sql, params, many, context):
                    if "FOR UPDATE" in sql:
                        reached_lock.set()
                    return execute(sql, params, many, context)

                try:
                    with connection.execute_wrapper(capture):
                        with self.assertRaises(BlockedUserError):
                            operation()
                finally:
                    connections.close_all()

            with ThreadPoolExecutor(max_workers=2) as pool:
                block_future = pool.submit(blocker)
                self.assertTrue(locked.wait(10))
                future = pool.submit(writer)
                try:
                    self.assertTrue(reached_lock.wait(10))
                finally:
                    release.set()
                block_future.result(timeout=10)
                future.result(timeout=10)
            self.assertFalse(Message.objects.exists())

    @skipUnlessDBFeature("has_select_for_update")
    def test_concurrent_read_marker_updates_keep_the_newest_timestamp(self):
        barrier = Barrier(2)
        newest = timezone.now()

        def advance(timestamp):
            try:
                barrier.wait(timeout=10)
                ConversationParticipant.objects.for_conversation(self.conv.pk).for_user(
                    self.alice
                ).advance_read_marker(timestamp)
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [
                pool.submit(advance, value)
                for value in (newest - timedelta(hours=1), newest)
            ]
            for future in futures:
                future.result(timeout=10)
        marker = (
            ConversationParticipant.objects.for_conversation(self.conv.pk)
            .for_user(self.alice)
            .get()
            .last_read_at
        )
        self.assertEqual(marker, newest)


# Chat service workflows


class ChatServiceTests(TestCase):
    def setUp(self):
        cache.clear()
        self.alice = User.objects.create_user(
            username="alice", password="testpassword123"
        )
        self.bob = User.objects.create_user(username="bob", password="testpassword123")
        self.carl = User.objects.create_user(
            username="carl", password="testpassword123"
        )

    def test_create_direct_and_get_or_create(self):
        conv, created = ChatService.create_direct(self.alice, self.bob)
        self.assertTrue(created)
        self.assertEqual(conv.kind, Conversation.Kind.DIRECT)
        self.assertEqual(
            ConversationAccessService.participant_ids(conv),
            sorted([self.alice.id, self.bob.id]),
        )

        same, created_again = ChatService.create_direct(self.bob, self.alice)
        self.assertFalse(created_again)
        self.assertEqual(same.id, conv.id)
        self.assertEqual(Conversation.objects.filter(kind="direct").count(), 1)

    def test_create_direct_self_rejected(self):
        with self.assertRaises(InvalidConversationError):
            ChatService.create_direct(self.alice, self.alice)

    def test_create_direct_blocked_refused(self):
        BlockService.block(self.alice, self.bob)
        with self.assertRaises(BlockedUserError):
            ChatService.create_direct(self.alice, self.bob)
        with self.assertRaises(BlockedUserError):
            ChatService.create_direct(self.bob, self.alice)

    def test_create_group(self):
        conv = ChatService.create_group(
            self.alice, name="Fans", member_ids=[self.bob.id, self.carl.id]
        )
        self.assertEqual(conv.kind, Conversation.Kind.GROUP)
        self.assertEqual(conv.name, "Fans")
        self.assertEqual(
            ConversationAccessService.participant_ids(conv),
            sorted([self.alice.id, self.bob.id, self.carl.id]),
        )

    def test_create_group_validation(self):
        with self.assertRaises(InvalidConversationError):
            ChatService.create_group(self.alice, name="  ", member_ids=[self.bob.id])
        with self.assertRaises(InvalidConversationError):
            ChatService.create_group(self.alice, name="Solo", member_ids=[])
        with self.assertRaises(InvalidConversationError):
            ChatService.create_group(
                self.alice, name="Ghost", member_ids=[uuid.uuid4()]
            )

    def test_send_and_history(self):
        conv, _ = ChatService.create_direct(self.alice, self.bob)
        msg = ChatService.send_message(self.alice, conv.id, "Hello Bob")
        self.assertEqual(msg["body"], "Hello Bob")
        self.assertEqual(msg["sender"], str(self.alice.id))
        self.assertEqual(msg["sender_username"], "alice")

        items, total = ChatService.history(self.bob, conv.id)
        self.assertEqual(total, 1)
        self.assertEqual(items[0]["body"], "Hello Bob")

    def test_send_validation(self):
        conv, _ = ChatService.create_direct(self.alice, self.bob)
        with self.assertRaises(InvalidMessageError):
            ChatService.send_message(self.alice, conv.id, "   ")
        with self.assertRaises(InvalidMessageError):
            ChatService.send_message(self.alice, conv.id, "x" * 2001)

    def test_send_not_participant(self):
        conv, _ = ChatService.create_direct(self.alice, self.bob)
        with self.assertRaises(NotParticipantError):
            ChatService.send_message(self.carl, conv.id, "intruder")
        with self.assertRaises(ConversationNotFound):
            ChatService.send_message(self.alice, 999999, "ghost")

    def test_send_direct_blocked_refused(self):
        conv, _ = ChatService.create_direct(self.alice, self.bob)
        BlockService.block(self.alice, self.bob)
        with self.assertRaises(BlockedUserError):
            ChatService.send_message(self.bob, conv.id, "blocked hi")

    def test_unread_counts_and_mark_read(self):
        conv, _ = ChatService.create_direct(self.alice, self.bob)
        ChatService.send_message(self.alice, conv.id, "one")
        ChatService.send_message(self.alice, conv.id, "two")

        detail = ChatService.conversation_detail(conv, self.bob)
        self.assertEqual(detail["unread_count"], 2)
        self.assertEqual(detail["last_message"]["body"], "two")

        ChatService.history(self.bob, conv.id)
        detail = ChatService.conversation_detail(conv, self.bob)
        self.assertEqual(detail["unread_count"], 0)

    def test_list_conversations(self):
        conv1, _ = ChatService.create_direct(self.alice, self.bob)
        conv2 = ChatService.create_group(
            self.alice, name="Fans", member_ids=[self.carl.id]
        )
        ChatService.send_message(self.bob, conv1.id, "hey")

        items = ChatService.list_conversations(self.alice)
        self.assertEqual(len(items), 2)
        # Most recently active first.
        self.assertEqual(items[0]["id"], conv1.id)
        self.assertEqual(items[0]["last_message"]["body"], "hey")
        self.assertIsNone(items[1]["last_message"])
        self.assertEqual(conv2.name, "Fans")

    def test_participants_are_read_from_database(self):
        conv, _ = ChatService.create_direct(self.alice, self.bob)
        self.assertEqual(
            ConversationAccessService.participant_ids(conv),
            sorted([self.alice.id, self.bob.id]),
        )
        ConversationParticipant.objects.create(conversation=conv, user=self.carl)
        self.assertEqual(
            ConversationAccessService.participant_ids(conv),
            sorted([self.alice.id, self.bob.id, self.carl.id]),
        )

    def test_require_participant(self):
        conv, _ = ChatService.create_direct(self.alice, self.bob)
        ConversationAccessService.require_participant(self.alice, conv)
        with self.assertRaises(NotParticipantError):
            ConversationAccessService.require_participant(self.carl, conv)

    def test_message_history_pagination(self):
        conv, _ = ChatService.create_direct(self.alice, self.bob)
        for i in range(5):
            ChatService.send_message(self.alice, conv.id, f"msg {i}")
        page1, total = ChatService.history(self.bob, conv.id, limit=2, offset=0)
        page2, _ = ChatService.history(self.bob, conv.id, limit=2, offset=2)
        self.assertEqual(total, 5)
        self.assertEqual([m["body"] for m in page1], ["msg 4", "msg 3"])
        self.assertEqual([m["body"] for m in page2], ["msg 2", "msg 1"])


class ChatReadMarkerTests(TestCase):
    def setUp(self):
        cache.clear()
        self.alice = User.objects.create_user(
            username="alice", password="testpassword123"
        )
        self.bob = User.objects.create_user(username="bob", password="testpassword123")
        self.conv, _ = ChatService.create_direct(self.alice, self.bob)
        for i in range(5):
            ChatService.send_message(self.bob, self.conv.id, f"msg{i}")

    def test_newest_page_marks_all_read(self):
        items, _ = ChatService.history(self.alice, self.conv.id, limit=2, offset=0)
        self.assertEqual([i["body"] for i in items], ["msg4", "msg3"])
        part = ConversationParticipant.objects.get(
            conversation=self.conv, user=self.alice
        )
        self.assertIsNotNone(part.last_read_at)
        self.assertEqual(
            ChatService.conversation_detail(self.conv, self.alice)["unread_count"], 0
        )

    def test_old_page_does_not_mark_unfetched_messages_read(self):
        items, _ = ChatService.history(self.alice, self.conv.id, limit=2, offset=3)
        self.assertEqual([i["body"] for i in items], ["msg1", "msg0"])
        part = ConversationParticipant.objects.get(
            conversation=self.conv, user=self.alice
        )
        # Marker must sit at the newest *fetched* message, so the 3 newer
        # messages the caller never received stay unread.
        detail = ChatService.conversation_detail(self.conv, self.alice)
        self.assertEqual(detail["unread_count"], 3)
        self.assertEqual(part.last_read_at, Message.objects.get(body="msg1").created_at)

    def test_marker_never_moves_backwards(self):
        ChatService.history(self.alice, self.conv.id, limit=2, offset=0)
        newest = ConversationParticipant.objects.get(
            conversation=self.conv, user=self.alice
        ).last_read_at
        ChatService.history(self.alice, self.conv.id, limit=2, offset=3)
        self.assertEqual(
            ConversationParticipant.objects.get(
                conversation=self.conv, user=self.alice
            ).last_read_at,
            newest,
        )


class ChatListQueryTests(TestCase):
    """The list loader must not fan out per conversation."""

    def setUp(self):
        cache.clear()
        self.alice = User.objects.create_user(
            username="alice", password="testpassword123"
        )
        self.bob = User.objects.create_user(username="bob", password="testpassword123")

    def _make_conversations(self, count):
        convs = []
        for i in range(count):
            conv = ChatService.create_group(
                self.alice, name=f"g{i}", member_ids=[self.bob.id]
            )
            ChatService.send_message(self.bob, conv.id, f"hello {i}")
            convs.append(conv)
        return convs

    def test_query_count_is_constant(self):
        # TestCase's outer transaction bypasses shared caches.
        for added, total in ((2, 2), (3, 5)):
            with self.subTest(conversations=total):
                self._make_conversations(added)
                with self.assertNumQueries(4):
                    items = ChatService.list_conversations(self.alice)
                self.assertEqual(len(items), total)

    def test_contents_match_per_conversation_reads(self):
        convs = self._make_conversations(5)
        items = ChatService.list_conversations(self.alice)
        self.assertEqual(len(items), 5)
        by_id = {i["id"]: i for i in items}
        for conv in convs:
            entry = by_id[conv.id]
            self.assertEqual(entry["unread_count"], 1)
            self.assertEqual(
                entry["last_message"]["body"], f"hello {convs.index(conv)}"
            )
            self.assertEqual(
                sorted(m["id"] for m in entry["members"]),
                sorted([str(self.alice.id), str(self.bob.id)]),
            )
        # Reading one conversation only changes that one.
        ChatService.history(self.alice, convs[0].id)
        by_id = {i["id"]: i for i in ChatService.list_conversations(self.alice)}
        self.assertEqual(by_id[convs[0].id]["unread_count"], 0)
        self.assertEqual(by_id[convs[1].id]["unread_count"], 1)

    def test_conversation_with_no_messages(self):
        conv = ChatService.create_group(
            self.alice, name="quiet", member_ids=[self.bob.id]
        )
        cache.clear()
        items = ChatService.list_conversations(self.alice)
        self.assertEqual(items[0]["id"], conv.id)
        self.assertIsNone(items[0]["last_message"])
        self.assertEqual(items[0]["unread_count"], 0)


class DirectConversationConcurrencyTests(TransactionTestCase):
    """create_direct must be safe under concurrent callers."""

    reset_sequences = True

    def setUp(self):
        cache.clear()
        self.alice = User.objects.create_user(
            username="alice", password="testpassword123"
        )
        self.bob = User.objects.create_user(username="bob", password="testpassword123")

    def _create_in_threads(self, count):
        barrier = threading.Barrier(count)
        results = []
        errors = []

        def worker(user, other):
            try:
                barrier.wait(timeout=10)
                conv, _ = ChatService.create_direct(user, other)
                results.append(conv.id)
            except Exception as exc:  # noqa: BLE001
                errors.append(exc)
            finally:
                # Worker threads get their own connection; leaving it open
                # would block the test database teardown.
                connections.close_all()

        threads = [
            threading.Thread(target=worker, args=(self.alice, self.bob))
            for _ in range(count)
        ]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=30)
        return results, errors

    @skipUnlessDBFeature("has_select_for_update")
    def test_concurrent_creates_make_one_conversation(self):
        results, errors = self._create_in_threads(4)
        self.assertEqual(errors, [])
        self.assertEqual(len(results), 4)
        # Every caller got the same conversation, and only one exists.
        self.assertEqual(len(set(results)), 1)
        self.assertEqual(Conversation.objects.filter(kind="direct").count(), 1)
        self.assertEqual(
            ConversationParticipant.objects.filter(conversation_id=results[0]).count(),
            2,
        )

    def test_create_direct_locks_both_user_rows_in_id_order(self):
        # Deterministic lock order is what keeps concurrent callers queuing
        # instead of deadlocking; assert the statement is actually issued.
        if not connection.features.has_select_for_update:
            self.skipTest("backend has no SELECT ... FOR UPDATE")
        locks = []

        def capture_lock(execute, sql, params, many, context):
            if "FOR UPDATE" in sql:
                locks.append((sql, tuple(params)))
            return execute(sql, params, many, context)

        with connection.execute_wrapper(capture_lock):
            ChatService.create_direct(self.alice, self.bob)
        self.assertEqual(len(locks), 1)
        sql, params = locks[0]
        # Assert bound UUID values, not psycopg's quoting/cast representation.
        self.assertEqual(
            [uuid.UUID(str(value)) for value in params],
            sorted([self.alice.id, self.bob.id]),
        )
        # Django may order by the selected column's ordinal instead of its name.
        self.assertRegex(sql, r'ORDER BY (?:1|"users_user"\."id"|"id") ASC')


# Presence behavior and Redis integration


class PresenceConnectionTests(SimpleTestCase):
    def setUp(self):
        self.user = SimpleNamespace(pk=uuid.uuid4())
        self.redis = install_presence_store(self)

    def test_duplicate_registration_and_stale_disconnect_are_idempotent(self):
        self.assertFalse(PresenceService.is_online(self.user.pk))
        self.assertTrue(PresenceService.connect(self.user, "a"))
        self.assertTrue(PresenceService.is_online(self.user.pk))
        self.assertFalse(PresenceService.connect(self.user, "a"))
        self.assertFalse(PresenceService.connect(self.user, "b"))
        self.assertFalse(PresenceService.disconnect(self.user, "a"))
        self.assertTrue(PresenceService.is_online(self.user.pk))
        self.assertFalse(PresenceService.disconnect(self.user, "a"))
        self.assertTrue(PresenceService.disconnect(self.user, "b"))
        self.assertFalse(PresenceService.is_online(self.user.pk))
        self.assertTrue(PresenceService.connect(self.user, "new"))
        self.assertFalse(PresenceService.disconnect(self.user, "b"))
        self.assertTrue(PresenceService.is_online(self.user.pk))

    def test_heartbeat_reports_online_not_just_a_first_registration(self):
        self.assertTrue(PresenceService.heartbeat(self.user, "a"))
        self.assertTrue(PresenceService.heartbeat(self.user, "a"))
        self.assertFalse(PresenceService.connect(self.user, "a"))
        self.assertEqual(self.redis.scard(PresenceService._key(self.user.pk)), 1)
        PresenceService.force_offline(self.user)
        self.assertFalse(PresenceService.is_online(self.user.pk))
        self.assertTrue(PresenceService.heartbeat(self.user, "a"))

    def test_presence_is_independent_of_django_query_cache(self):
        PresenceService.connect(self.user, "a")
        cache.clear()
        self.assertTrue(PresenceService.is_online(self.user.pk))

    def test_online_map_normalizes_deduplicates_and_batches_counts(self):
        unknown = uuid.uuid4()
        PresenceService.connect(self.user, "a")
        with patch.object(
            self.redis, "pipeline", wraps=self.redis.pipeline
        ) as pipeline:
            result = PresenceService.online_map(
                [unknown, str(self.user.pk), self.user.pk]
            )
        self.assertEqual(list(result), [unknown, self.user.pk])
        self.assertEqual(result, {unknown: False, self.user.pk: True})
        pipeline.assert_called_once_with(transaction=False)
        with patch.object(PresenceService, "_client") as client:
            self.assertEqual(PresenceService.online_map([]), {})
            client.assert_not_called()

    def test_force_offline_only_removes_the_requested_user(self):
        other = SimpleNamespace(pk=uuid.uuid4())
        PresenceService.connect(self.user, "a")
        PresenceService.connect(other, "b")
        PresenceService.force_offline(self.user)
        self.assertEqual(
            PresenceService.online_map([self.user.pk, other.pk]),
            {self.user.pk: False, other.pk: True},
        )

    def test_redis_outage_never_fabricates_a_transition(self):
        with patch.object(PresenceService, "_client", side_effect=RedisConnectionError):
            self.assertFalse(PresenceService.connect(self.user, "a"))
            self.assertFalse(PresenceService.disconnect(self.user, "a"))
            self.assertFalse(PresenceService.heartbeat(self.user, "a"))
            self.assertFalse(PresenceService.is_online(self.user.pk))
            self.assertEqual(
                PresenceService.online_map([self.user.pk]), {self.user.pk: False}
            )
            PresenceService.force_offline(self.user)

    def test_programming_errors_are_not_hidden_as_store_outages(self):
        with patch.object(PresenceService, "_client", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                PresenceService.connect(self.user, "a")


@skipUnless(
    os.environ.get("REDIS_CHANNEL_URL"), "Redis integration URL is not configured"
)
class PresenceRedisIntegrationTests(SimpleTestCase):
    def setUp(self):
        self.user = SimpleNamespace(pk=uuid.uuid4())
        # Never use the live Channels database or flush shared Redis state.
        url = urlsplit(settings.PRESENCE_REDIS_URL)
        isolated_url = urlunsplit(url._replace(path="/15"))
        self.override = override_settings(PRESENCE_REDIS_URL=isolated_url)
        self.override.enable()
        self.addCleanup(self.override.disable)
        self.client = PresenceService._client()
        self.client.ping()
        self.key = PresenceService._key(self.user.pk)
        self.addCleanup(self.client.delete, self.key)

    def test_concurrent_connections_emit_one_online_and_one_offline_transition(self):
        connections = [f"socket-{i}" for i in range(16)]
        with ThreadPoolExecutor(max_workers=8) as pool:
            online = list(
                pool.map(
                    lambda token: PresenceService.connect(self.user, token), connections
                )
            )
        self.assertEqual(sum(online), 1)
        self.assertEqual(self.client.type(self.key), "set")
        self.assertEqual(self.client.scard(self.key), 16)
        self.assertEqual(self.client.ttl(self.key), -1)
        with ThreadPoolExecutor(max_workers=8) as pool:
            offline = list(
                pool.map(
                    lambda token: PresenceService.disconnect(self.user, token),
                    connections,
                )
            )
        self.assertEqual(sum(offline), 1)
        self.assertFalse(PresenceService.is_online(self.user.pk))
        self.assertEqual(self.client.exists(self.key), 0)

    def test_heartbeat_recovers_after_store_reset_without_adding_expiry(self):
        self.assertTrue(PresenceService.connect(self.user, "a"))
        self.assertEqual(self.client.ttl(self.key), -1)
        self.client.delete(self.key)
        self.assertTrue(PresenceService.heartbeat(self.user, "a"))
        self.assertEqual(self.client.smembers(self.key), {"a"})
        self.assertEqual(self.client.ttl(self.key), -1)
        self.assertFalse(PresenceService.connect(self.user, "a"))

    def test_stale_disconnect_does_not_clear_a_new_connection(self):
        self.assertTrue(PresenceService.connect(self.user, "old"))
        self.assertTrue(PresenceService.disconnect(self.user, "old"))
        self.assertTrue(PresenceService.connect(self.user, "new"))
        self.assertFalse(PresenceService.disconnect(self.user, "old"))
        self.assertEqual(self.client.smembers(self.key), {"new"})

    def test_independent_clients_share_presence_state(self):
        other = Redis.from_url(settings.PRESENCE_REDIS_URL, decode_responses=True)
        self.addCleanup(other.close)
        self.assertTrue(PresenceService.connect(self.user, "first-worker"))
        with patch.object(PresenceService, "_client", return_value=other):
            self.assertFalse(PresenceService.connect(self.user, "second-worker"))
            self.assertFalse(PresenceService.disconnect(self.user, "first-worker"))
        self.assertEqual(
            PresenceService.online_map([self.user.pk]), {self.user.pk: True}
        )
        self.assertEqual(self.client.smembers(self.key), {"second-worker"})


# WebSocket lifecycle and parallel execution


class WebsocketCommunicator(_BaseCommunicator):
    """Test communicator that behaves like a browser: always sends Origin.

    Channels' AllowedHostsOriginValidator rejects handshakes with no Origin
    header at all (bare close), which is not what browsers do — they always
    send one. Defaulting it here keeps the tests focused on JWT auth.
    """

    def __init__(self, application, path, headers=None, **kwargs):
        headers = list(headers or [])
        if not any(name.lower() == b"origin" for name, _ in headers):
            headers.append((b"origin", b"https://localhost"))
        super().__init__(application, path, headers=headers, **kwargs)


class CommunicatorTestCase(unittest.IsolatedAsyncioTestCase):
    # Tells Django's runner these tests need the test database. Without it,
    # plain asyncio test cases are assumed DB-free and the runner skips test
    # DB setup entirely (queries would hit the dev database!).
    databases = {"default"}

    def __getstate__(self):
        # Django pickles discovered test instances before sending them to its
        # parallel workers. IsolatedAsyncioTestCase's Context isn't picklable.
        state = self.__dict__.copy()
        state.pop("_asyncioTestContext", None)
        return state

    def __setstate__(self, state):
        self.__dict__.update(state)
        # Create the context in the worker; unittest shares it across async
        # setup, the test, and teardown, retaining the usual isolation.
        self._asyncioTestContext = contextvars.copy_context()

    async def asyncSetUp(self):
        install_presence_store(self)
        # The ORM runs on sync_to_async's thread. Close that thread's connection
        # even after a failed setup/test so PostgreSQL can drop the test database.
        self.addAsyncCleanup(sync_to_async(connections.close_all))
        await sync_to_async(cache.clear)()
        tag = uuid.uuid4().hex[:10]
        self.alice = await sync_to_async(User.objects.create_user)(
            username=f"alice_{tag}", password="testpassword123"
        )
        self.bob = await sync_to_async(User.objects.create_user)(
            username=f"bob_{tag}", password="testpassword123"
        )
        self.carl = await sync_to_async(User.objects.create_user)(
            username=f"carl_{tag}", password="testpassword123"
        )
        self.alice_token = str(AccessToken.for_user(self.alice))
        self.bob_token = str(AccessToken.for_user(self.bob))
        self.communicators = []

    async def asyncTearDown(self):
        for comm in self.communicators:
            try:
                await comm.disconnect()
            except Exception:
                pass
        await sync_to_async(self._cleanup_db)()
        await sync_to_async(cache.clear)()

    def _cleanup_db(self):
        Message.objects.all().delete()
        ConversationParticipant.objects.all().delete()
        Conversation.objects.all().delete()
        Block.objects.all().delete()
        User.objects.filter(
            username__in=[self.alice.username, self.bob.username, self.carl.username]
        ).delete()

    def track(self, comm):
        self.communicators.append(comm)
        return comm

    async def make_direct(self):
        return await sync_to_async(ChatService.create_direct)(self.alice, self.bob)

    def cookie_headers(self, token):
        from dj_rest_auth.app_settings import api_settings

        return [(b"cookie", f"{api_settings.JWT_AUTH_COOKIE}={token}".encode())]


class ChatConsumerTests(CommunicatorTestCase):
    async def open_chat(self, token=None):
        conv, _ = await self.make_direct()
        comm = self.track(
            WebsocketCommunicator(
                application,
                f"/ws/chat/{conv.pk}/",
                headers=self.cookie_headers(token or self.alice_token),
            )
        )
        self.assertTrue((await comm.connect())[0])
        return conv, comm

    async def test_malformed_and_wrong_type_frames_leave_socket_usable(self):
        _, comm = await self.open_chat()
        await comm.send_to(text_data="not-json")
        self.assertEqual((await comm.receive_json_from())["code"], "invalid_json")
        await comm.send_json_to(["not", "an", "object"])
        self.assertEqual((await comm.receive_json_from())["code"], "invalid_frame")
        await comm.send_to(bytes_data=b"binary")
        self.assertEqual((await comm.receive_json_from())["code"], "invalid_json")
        for body in (1, False, ["message"], {"message": "bad"}, None):
            await comm.send_json_to({"body": body})
            self.assertEqual(
                (await comm.receive_json_from())["code"], "invalid_message"
            )
        await comm.send_json_to({"action": "ping"})
        self.assertEqual(await comm.receive_json_from(), {"action": "pong"})
        self.assertEqual(await sync_to_async(Message.objects.count)(), 0)

    async def test_client_message_id_remains_an_unrestricted_correlation_value(self):
        _, comm = await self.open_chat()
        correlation = {"client": "x" * 100}
        for body in ("First", "Second"):
            await comm.send_json_to({"body": body, "client_msg_id": correlation})
            event = await comm.receive_json_from()
            self.assertEqual(event["client_msg_id"], correlation)
            self.assertEqual(event["message"]["body"], body)
        self.assertEqual(await sync_to_async(Message.objects.count)(), 2)

    async def test_membership_removal_closes_open_socket_on_ping(self):
        conv, comm = await self.open_chat()
        await sync_to_async(
            lambda: (
                ConversationParticipant.objects.for_conversation(conv.pk)
                .for_user(self.alice)
                .delete()
            )
        )()
        await comm.send_json_to({"action": "ping"})
        self.assertEqual(
            await comm.receive_output(timeout=2),
            {"type": "websocket.close", "code": 4403},
        )

    async def test_membership_removal_prevents_outbound_delivery(self):
        conv, comm = await self.open_chat()
        message = await sync_to_async(ChatService.send_message)(
            self.bob, conv.pk, "Private"
        )
        await sync_to_async(
            lambda: (
                ConversationParticipant.objects.for_conversation(conv.pk)
                .for_user(self.alice)
                .delete()
            )
        )()
        await get_channel_layer().group_send(
            f"chat_{conv.pk}", {"type": "chat.message", "message": message}
        )
        self.assertEqual(
            await comm.receive_output(timeout=2),
            {"type": "websocket.close", "code": 4403},
        )

    async def test_deleted_conversation_closes_open_socket(self):
        conv, comm = await self.open_chat()
        await sync_to_async(conv.delete)()
        await comm.send_json_to({"action": "ping"})
        self.assertEqual(
            await comm.receive_output(timeout=2),
            {"type": "websocket.close", "code": 4404},
        )

    async def test_broadcast_failure_keeps_committed_message_for_history(self):
        conv, comm = await self.open_chat()
        with patch(
            "channels.layers.InMemoryChannelLayer.group_send",
            new=AsyncMock(side_effect=ConnectionError),
        ):
            await comm.send_json_to({"body": "Saved despite broadcast outage"})
            self.assertEqual(
                await comm.receive_output(timeout=2),
                {"type": "websocket.close", "code": 1011},
            )
        items, total = await sync_to_async(ChatService.history)(self.bob, conv.pk)
        self.assertEqual(total, 1)
        self.assertEqual(items[0]["body"], "Saved despite broadcast outage")

    async def change_alice_password(self):
        def change():
            self.alice.set_password("ChangedCinemaPassword!42")
            self.alice.save(update_fields=["password"])

        await sync_to_async(change)()

    async def test_password_change_revokes_cookie_on_new_connection(self):
        conv, _ = await self.make_direct()
        await self.change_alice_password()
        comm = self.track(
            WebsocketCommunicator(
                application,
                f"/ws/chat/{conv.id}/",
                headers=self.cookie_headers(self.alice_token),
            )
        )
        connected, code = await comm.connect()
        self.assertFalse(connected)
        self.assertEqual(code, 4401)

    async def test_password_change_revokes_an_already_open_socket(self):
        conv, _ = await self.make_direct()
        comm = self.track(
            WebsocketCommunicator(
                application,
                f"/ws/chat/{conv.id}/",
                headers=self.cookie_headers(self.alice_token),
            )
        )
        self.assertTrue((await comm.connect())[0])
        await self.change_alice_password()
        await comm.send_json_to({"action": "ping"})
        output = await comm.receive_output(timeout=2)
        self.assertEqual(output, {"type": "websocket.close", "code": 4401})

    async def test_password_change_blocks_delivery_to_an_open_socket(self):
        conv, _ = await self.make_direct()
        alice = self.track(
            WebsocketCommunicator(
                application,
                f"/ws/chat/{conv.id}/",
                headers=self.cookie_headers(self.alice_token),
            )
        )
        bob = self.track(
            WebsocketCommunicator(
                application,
                f"/ws/chat/{conv.id}/",
                headers=self.cookie_headers(self.bob_token),
            )
        )
        self.assertTrue((await alice.connect())[0])
        self.assertTrue((await bob.connect())[0])
        await self.change_alice_password()
        await bob.send_json_to({"action": "send", "body": "Private after recovery"})
        output = await alice.receive_output(timeout=2)
        self.assertEqual(output, {"type": "websocket.close", "code": 4401})
        self.assertEqual((await bob.receive_json_from())["type"], "message")

    async def test_connect_ok_via_cookie(self):
        conv, _ = await self.make_direct()
        comm = self.track(
            WebsocketCommunicator(
                application,
                f"/ws/chat/{conv.id}/",
                headers=self.cookie_headers(self.alice_token),
            )
        )
        connected, subprotocol = await comm.connect()
        self.assertTrue(connected)
        # Nothing is negotiated: auth arrived via the HttpOnly cookie.
        self.assertIsNone(subprotocol)

    async def test_connect_subprotocol_token_ignored(self):
        # A bearer token in the handshake must NOT authenticate, even when
        # valid: accepting it would put the secret back in JavaScript memory.
        conv, _ = await self.make_direct()
        comm = self.track(
            WebsocketCommunicator(
                application,
                f"/ws/chat/{conv.id}/",
                subprotocols=["jwt", self.alice_token],
            )
        )
        connected, code = await comm.connect()
        self.assertFalse(connected)
        self.assertEqual(code, 4401)

    async def test_connect_no_auth_rejected(self):
        conv, _ = await self.make_direct()
        comm = self.track(WebsocketCommunicator(application, f"/ws/chat/{conv.id}/"))
        connected, code = await comm.connect()
        self.assertFalse(connected)
        self.assertEqual(code, 4401)

    async def test_connect_bad_token_rejected(self):
        conv, _ = await self.make_direct()
        comm = self.track(
            WebsocketCommunicator(
                application,
                f"/ws/chat/{conv.id}/",
                headers=self.cookie_headers("not.a.token"),
            )
        )
        connected, code = await comm.connect()
        self.assertFalse(connected)
        self.assertEqual(code, 4401)

    async def test_connect_query_token_rejected(self):
        conv, _ = await self.make_direct()
        comm = self.track(
            WebsocketCommunicator(
                application,
                f"/ws/chat/{conv.id}/?token={self.alice_token}",
                headers=self.cookie_headers(self.alice_token),
            )
        )
        connected, code = await comm.connect()
        self.assertFalse(connected)
        self.assertEqual(code, 4401)

    async def test_connect_bad_origin_denied(self):
        conv, _ = await self.make_direct()
        comm = self.track(
            _BaseCommunicator(
                application,
                f"/ws/chat/{conv.id}/",
                headers=[(b"origin", b"https://evil.example")]
                + self.cookie_headers(self.alice_token),
            )
        )
        connected, _ = await comm.connect()
        # OriginValidator denies with a bare close (no application code).
        self.assertFalse(connected)

    async def test_connect_not_participant_rejected(self):
        conv, _ = await self.make_direct()
        comm = self.track(
            WebsocketCommunicator(
                application,
                f"/ws/chat/{conv.id}/",
                headers=self.cookie_headers(str(AccessToken.for_user(self.carl))),
            )
        )
        connected, code = await comm.connect()
        self.assertFalse(connected)
        self.assertEqual(code, 4403)

    async def test_connect_missing_conversation(self):
        comm = self.track(
            WebsocketCommunicator(
                application,
                "/ws/chat/999999/",
                headers=self.cookie_headers(self.alice_token),
            )
        )
        connected, code = await comm.connect()
        self.assertFalse(connected)
        self.assertEqual(code, 4404)

    async def test_send_and_receive(self):
        conv, _ = await self.make_direct()
        alice_comm = self.track(
            WebsocketCommunicator(
                application,
                f"/ws/chat/{conv.id}/",
                headers=self.cookie_headers(self.alice_token),
            )
        )
        bob_comm = self.track(
            WebsocketCommunicator(
                application,
                f"/ws/chat/{conv.id}/",
                headers=self.cookie_headers(self.bob_token),
            )
        )
        self.assertTrue((await alice_comm.connect())[0])
        self.assertTrue((await bob_comm.connect())[0])

        await alice_comm.send_json_to(
            {"action": "send", "body": "Hello Bob", "client_msg_id": "c1"}
        )

        echo = await alice_comm.receive_json_from()
        self.assertEqual(echo["type"], "message")
        self.assertEqual(echo["message"]["body"], "Hello Bob")
        self.assertEqual(echo["message"]["sender"], str(self.alice.id))
        self.assertEqual(echo["client_msg_id"], "c1")

        received = await bob_comm.receive_json_from()
        self.assertEqual(received["type"], "message")
        self.assertEqual(received["message"]["body"], "Hello Bob")
        self.assertNotIn("client_msg_id", received)

    async def test_send_invalid_body_stays_connected(self):
        conv, _ = await self.make_direct()
        comm = self.track(
            WebsocketCommunicator(
                application,
                f"/ws/chat/{conv.id}/",
                headers=self.cookie_headers(self.alice_token),
            )
        )
        self.assertTrue((await comm.connect())[0])
        await comm.send_json_to({"action": "send", "body": "   "})
        error = await comm.receive_json_from()
        self.assertEqual(error["type"], "error")
        self.assertEqual(error["code"], "invalid_message")

        await comm.send_json_to({"action": "ping"})
        self.assertEqual(await comm.receive_json_from(), {"action": "pong"})

    async def test_send_unknown_action(self):
        conv, _ = await self.make_direct()
        comm = self.track(
            WebsocketCommunicator(
                application,
                f"/ws/chat/{conv.id}/",
                headers=self.cookie_headers(self.alice_token),
            )
        )
        self.assertTrue((await comm.connect())[0])
        await comm.send_json_to({"action": "explode"})
        error = await comm.receive_json_from()
        self.assertEqual(error["type"], "error")
        self.assertEqual(error["code"], "unknown_action")

    async def test_blocked_direct_send_refused(self):
        conv, _ = await self.make_direct()
        await sync_to_async(BlockService.block)(self.alice, self.bob)
        bob_comm = self.track(
            WebsocketCommunicator(
                application,
                f"/ws/chat/{conv.id}/",
                headers=self.cookie_headers(self.bob_token),
            )
        )
        self.assertTrue((await bob_comm.connect())[0])
        await bob_comm.send_json_to({"action": "send", "body": "you up?"})
        error = await bob_comm.receive_json_from()
        self.assertEqual(error["type"], "error")
        self.assertEqual(error["code"], "blocked")

    async def test_blocked_group_member_skipped(self):
        conv = await sync_to_async(ChatService.create_group)(
            self.alice, name="Trio", member_ids=[self.bob.id, self.carl.id]
        )
        await sync_to_async(BlockService.block)(self.alice, self.bob)

        alice_comm = self.track(
            WebsocketCommunicator(
                application,
                f"/ws/chat/{conv.id}/",
                headers=self.cookie_headers(self.alice_token),
            )
        )
        bob_comm = self.track(
            WebsocketCommunicator(
                application,
                f"/ws/chat/{conv.id}/",
                headers=self.cookie_headers(self.bob_token),
            )
        )
        carl_comm = self.track(
            WebsocketCommunicator(
                application,
                f"/ws/chat/{conv.id}/",
                headers=self.cookie_headers(str(AccessToken.for_user(self.carl))),
            )
        )
        for comm in (alice_comm, bob_comm, carl_comm):
            self.assertTrue((await comm.connect())[0])

        await bob_comm.send_json_to({"action": "send", "body": "hi all"})
        # Sender echo + unblocked member receive; blocker gets nothing.
        echo = await bob_comm.receive_json_from()
        self.assertEqual(echo["message"]["body"], "hi all")
        got = await carl_comm.receive_json_from()
        self.assertEqual(got["message"]["body"], "hi all")
        self.assertTrue(await alice_comm.receive_nothing())


class PresenceConsumerTests(CommunicatorTestCase):
    async def open_presence(self, token):
        comm = self.track(
            WebsocketCommunicator(
                application, "/ws/presence/", headers=self.cookie_headers(token)
            )
        )
        self.assertTrue((await comm.connect())[0])
        return comm

    async def test_multiple_tabs_only_emit_offline_when_last_connection_closes(self):
        first = await self.open_presence(self.alice_token)
        self.assertEqual((await first.receive_json_from())["event"], "online")
        second = await self.open_presence(self.alice_token)
        self.assertTrue(await second.receive_nothing())
        bob = await self.open_presence(self.bob_token)
        await bob.receive_json_from()
        await first.receive_json_from()
        await second.receive_json_from()
        await first.disconnect()
        self.assertTrue(await bob.receive_nothing())
        self.assertTrue(await sync_to_async(PresenceService.is_online)(self.alice.pk))
        await second.disconnect()
        event = await bob.receive_json_from()
        self.assertEqual(
            event,
            {"type": "presence", "event": "offline", "user_id": str(self.alice.pk)},
        )

    async def test_presence_store_failure_does_not_kill_heartbeat_connection(self):
        comm = await self.open_presence(self.alice_token)
        await comm.receive_json_from()
        with patch(
            "apps.chat.services.PresenceService._client",
            side_effect=RedisConnectionError,
        ):
            await comm.send_json_to({"action": "heartbeat"})
            self.assertEqual(
                await comm.receive_json_from(),
                {"action": "heartbeat_ack", "online": False},
            )
        await comm.send_json_to({"action": "heartbeat"})
        self.assertEqual(
            await comm.receive_json_from(), {"action": "heartbeat_ack", "online": True}
        )

    async def test_password_revocation_closes_presence_socket_and_removes_registration(
        self,
    ):
        comm = await self.open_presence(self.alice_token)
        await comm.receive_json_from()

        def change():
            self.alice.set_password("ChangedChatPassword!42")
            self.alice.save(update_fields=["password"])

        await sync_to_async(change)()
        await comm.send_json_to({"action": "heartbeat"})
        self.assertEqual(
            await comm.receive_output(timeout=2),
            {"type": "websocket.close", "code": 4401},
        )
        await comm.disconnect()
        self.assertFalse(await sync_to_async(PresenceService.is_online)(self.alice.pk))

    async def test_online_offline_events(self):
        alice_comm = self.track(
            WebsocketCommunicator(
                application,
                "/ws/presence/",
                headers=self.cookie_headers(self.alice_token),
            )
        )
        bob_comm = self.track(
            WebsocketCommunicator(
                application,
                "/ws/presence/",
                headers=self.cookie_headers(self.bob_token),
            )
        )
        self.assertTrue((await alice_comm.connect())[0])
        # Own online event (already a group member when broadcast).
        own = await alice_comm.receive_json_from()
        self.assertEqual(
            own, {"type": "presence", "event": "online", "user_id": str(self.alice.id)}
        )
        self.assertTrue(await sync_to_async(PresenceService.is_online)(self.alice.id))

        self.assertTrue((await bob_comm.connect())[0])
        await bob_comm.receive_json_from()  # bob's own online event
        bob_online = await alice_comm.receive_json_from()
        self.assertEqual(
            bob_online,
            {"type": "presence", "event": "online", "user_id": str(self.bob.id)},
        )

        await alice_comm.disconnect()
        offline = await bob_comm.receive_json_from()
        self.assertEqual(
            offline,
            {"type": "presence", "event": "offline", "user_id": str(self.alice.id)},
        )
        self.assertFalse(await sync_to_async(PresenceService.is_online)(self.alice.id))

    async def test_heartbeat(self):
        comm = self.track(
            WebsocketCommunicator(
                application,
                "/ws/presence/",
                headers=self.cookie_headers(self.alice_token),
            )
        )
        self.assertTrue((await comm.connect())[0])
        await comm.receive_json_from()  # own online event
        await comm.send_json_to({"action": "heartbeat"})
        ack = await comm.receive_json_from()
        self.assertEqual(ack, {"action": "heartbeat_ack", "online": True})

    async def test_presence_no_auth_rejected(self):
        comm = self.track(WebsocketCommunicator(application, "/ws/presence/"))
        connected, code = await comm.connect()
        self.assertFalse(connected)
        self.assertEqual(code, 4401)


class ParallelConsumerSerializationTests(SimpleTestCase):
    def test_consumer_suites_round_trip_through_the_worker_pickler(self):
        loader = unittest.TestLoader()
        for case_class in (
            ChatConsumerTests,
            PresenceConsumerTests,
        ):
            with self.subTest(case=case_class.__name__):
                suite = loader.loadTestsFromTestCase(case_class)
                # Trusted, locally constructed test objects; no external pickle input.
                restored = pickle.loads(ForkingPickler.dumps(suite))  # nosec B301
                self.assertEqual(
                    [case.id() for case in restored],
                    [case.id() for case in suite],
                )
                for original, copied in zip(suite, restored):
                    self.assertEqual(copied.databases, {"default"})
                    self.assertIsNone(copied._asyncioRunner)
                    self.assertIsInstance(
                        copied._asyncioTestContext, contextvars.Context
                    )
                    self.assertIsNot(
                        copied._asyncioTestContext, original._asyncioTestContext
                    )

    def test_context_is_recreated_from_worker_state_and_isolated_per_test(self):
        marker = contextvars.ContextVar("parallel_test_marker")
        original = ChatConsumerTests("test_connect_no_auth_rejected")
        original._asyncioTestContext.run(marker.set, "parent-only")
        payload = ForkingPickler.dumps(original)

        token = marker.set("worker")
        try:
            # Payload was serialized from our own test object above.
            first = pickle.loads(payload)  # nosec B301
            second = pickle.loads(payload)  # nosec B301
        finally:
            marker.reset(token)

        self.assertEqual(first._asyncioTestContext.get(marker), "worker")
        first._asyncioTestContext.run(marker.set, "first-test")
        self.assertEqual(second._asyncioTestContext.get(marker), "worker")
        self.assertEqual(original._asyncioTestContext.get(marker), "parent-only")
