from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase

from apps.chat.exceptions import (
    BlockedUserError,
    ConversationNotFound,
    InvalidConversationError,
    InvalidMessageError,
    NotParticipantError,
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
            ConversationAccessService.participant_ids(conv), [self.alice.id, self.bob.id]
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
            ChatService.create_group(self.alice, name="Ghost", member_ids=[999999])

    def test_send_and_history(self):
        conv, _ = ChatService.create_direct(self.alice, self.bob)
        msg = ChatService.send_message(self.alice, conv.id, "Hello Bob")
        self.assertEqual(msg["body"], "Hello Bob")
        self.assertEqual(msg["sender"], self.alice.id)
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
            [self.alice.id, self.bob.id],
        )
        # Simulate a membership change outside the service: cache goes stale…
        ConversationParticipant.objects.create(conversation=conv, user=self.carl)
        self.assertEqual(
            ConversationAccessService.participant_ids(conv),
            [self.alice.id, self.bob.id],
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
        self.assertTrue(PresenceService.heartbeat(self.alice))
        self.assertEqual(
            PresenceService.online_map([self.alice.id, 999999]),
            {self.alice.id: True, 999999: False},
        )
