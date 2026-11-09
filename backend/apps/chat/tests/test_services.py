import threading
import uuid

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db import connection, connections
from django.test import TestCase, TransactionTestCase
from django.test.testcases import skipUnlessDBFeature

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
    ChatService,
    ConversationAccessService,
    PresenceService,
)
from apps.social.services.block import BlockService

User = get_user_model()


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

    def test_participant_cache_invalidation(self):
        conv, _ = ChatService.create_direct(self.alice, self.bob)
        self.assertEqual(
            ConversationAccessService.participant_ids(conv),
            sorted([self.alice.id, self.bob.id]),
        )
        # Simulate a membership change outside the service: cache goes stale…
        ConversationParticipant.objects.create(conversation=conv, user=self.carl)
        self.assertEqual(
            ConversationAccessService.participant_ids(conv),
            sorted([self.alice.id, self.bob.id]),
        )
        # …until invalidated.
        ConversationAccessService.invalidate(conv.id)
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


class PresenceServiceTests(TestCase):
    def setUp(self):
        cache.clear()
        self.alice = User.objects.create_user(
            username="alice", password="testpassword123"
        )

    def test_connect_disconnect_refcount(self):
        self.assertFalse(PresenceService.is_online(self.alice.id))
        self.assertTrue(PresenceService.connect(self.alice))
        self.assertTrue(PresenceService.is_online(self.alice.id))
        # Second connection: already online.
        self.assertFalse(PresenceService.connect(self.alice))
        self.assertTrue(PresenceService.is_online(self.alice.id))
        # First disconnect: still online.
        self.assertFalse(PresenceService.disconnect(self.alice))
        self.assertTrue(PresenceService.is_online(self.alice.id))
        # Last disconnect: offline.
        self.assertTrue(PresenceService.disconnect(self.alice))
        self.assertFalse(PresenceService.is_online(self.alice.id))

    def test_heartbeat_and_map(self):
        PresenceService.connect(self.alice)
        other_id = uuid.uuid4()
        self.assertTrue(PresenceService.heartbeat(self.alice))
        self.assertEqual(
            PresenceService.online_map([self.alice.id, other_id]),
            {self.alice.id: True, other_id: False},
        )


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

    def test_history_busts_conversation_list_cache(self):
        # Warm the list cache while all 5 are unread.
        self.assertEqual(
            ChatService.list_conversations(self.alice)[0]["unread_count"], 5
        )
        ChatService.history(self.alice, self.conv.id, limit=2, offset=0)
        # Without a version bump this would still report the cached 5.
        self.assertEqual(
            ChatService.list_conversations(self.alice)[0]["unread_count"], 0
        )


class ChatListQueryTests(TestCase):
    """The list loader must not fan out per conversation."""

    def setUp(self):
        cache.clear()
        self.alice = User.objects.create_user(
            username="alice", password="testpassword123"
        )
        self.bob = User.objects.create_user(username="bob", password="testpassword123")

    def _make_conversations(self, count, reset=True):
        convs = []
        for i in range(count):
            conv = ChatService.create_group(
                self.alice, name=f"g{i}", member_ids=[self.bob.id]
            )
            ChatService.send_message(self.bob, conv.id, f"hello {i}")
            convs.append(conv)
        if reset:
            cache.clear()
        return convs

    def test_query_count_is_constant(self):
        self._make_conversations(2)
        with self.assertNumQueries(4):
            items = ChatService.list_conversations(self.alice)
        self.assertEqual(len(items), 2)
        # Served from cache: no queries at all.
        with self.assertNumQueries(0):
            items = ChatService.list_conversations(self.alice)
        self.assertEqual(len(items), 2)
        cache.clear()
        self._make_conversations(3, reset=False)
        with self.assertNumQueries(4):
            items = ChatService.list_conversations(self.alice)
        self.assertEqual(len(items), 5)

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

    def test_reverse_caller_reuses_same_conversation(self):
        first, created = ChatService.create_direct(self.alice, self.bob)
        second, created_again = ChatService.create_direct(self.bob, self.alice)
        self.assertTrue(created)
        self.assertFalse(created_again)
        self.assertEqual(first.id, second.id)
        self.assertEqual(Conversation.objects.filter(kind="direct").count(), 1)


class ChatQuerySetTests(TestCase):
    def setUp(self):
        super().setUp()
        cache.clear()
        self.addCleanup(cache.clear)
        self.alice = User.objects.create_user(username="chat_query_alice")
        self.bob = User.objects.create_user(username="chat_query_bob")
        self.carl = User.objects.create_user(username="chat_query_carl")
        self.conv, _ = ChatService.create_direct(self.alice, self.bob)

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
