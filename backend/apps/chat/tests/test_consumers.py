import contextvars
import unittest
import uuid

from asgiref.sync import sync_to_async
from channels.testing import WebsocketCommunicator as _BaseCommunicator
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db import connections
from rest_framework_simplejwt.tokens import AccessToken

from apps.chat.models import (
    Conversation,
    ConversationParticipant,
    Message,
)
from apps.chat.services import ChatService, PresenceService
from apps.social.models import Block
from apps.social.services.block import BlockService
from core.asgi import application

User = get_user_model()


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
