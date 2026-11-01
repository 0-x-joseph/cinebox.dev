import asyncio
import gzip
import json
import uuid
from contextlib import redirect_stderr
from io import StringIO
from unittest.mock import AsyncMock, Mock, patch

import httpx
import jwt
from asgiref.sync import iscoroutinefunction, sync_to_async
from asgiref.testing import ApplicationCommunicator
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.asgi import get_asgi_application
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import (
    AsyncClient,
    AsyncRequestFactory,
    SimpleTestCase,
    TestCase,
    TransactionTestCase,
)
from django.urls import include, path, reverse
from drf_spectacular.generators import SchemaGenerator
from drf_spectacular.validation import validate_schema
from rest_framework.test import APIClient, APIRequestFactory, force_authenticate
from rest_framework.views import APIView
from rest_framework_simplejwt.tokens import AccessToken

from apps.ai_gateway.client import AIClient
from apps.ai_gateway.exceptions import AIGatewayError
from apps.ai_gateway.serializers import (
    AIChatRequestSerializer,
    AIInteractionRequestSerializer,
)
from apps.ai_gateway.services.chat import AIChatService
from apps.ai_gateway.services.proxy import AIProxyService
from apps.ai_gateway.views import ai_chat_relay

User = get_user_model()


class GatewayRequestTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="gateway-owner")
        self.client = APIClient()
        self.client.force_authenticate(self.user)
        self.requests = []
        self.status = 200
        self.body = b'{"results":[],"source":"content-based"}'
        self.headers = {"content-type": "application/json"}

        def receive(request):
            self.requests.append(request)
            return httpx.Response(self.status, content=self.body, headers=self.headers)

        client = httpx.Client
        self.enterContext(
            patch(
                "apps.ai_gateway.client.httpx.Client",
                side_effect=lambda **kwargs: client(
                    transport=httpx.MockTransport(receive), **kwargs
                ),
            )
        )

    def test_interaction_payload_status_and_response_remain_unwrapped(self):
        payload = {
            "user_id": "untrusted-body-identity",
            "tmdb_id": 550,
            "content_type": "movie",
            "action": "rate",
            "rating_value": 8.0,
            "metadata": {"preserved": True},
        }
        self.status = 201
        self.body = b'{"status":"success","interaction_id":42}'
        response = self.client.post(
            reverse("ai-interaction"),
            payload,
            format="json",
            HTTP_X_INTERNAL_AUTH="forged",
            HTTP_AUTHORIZATION="not-forwarded",
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.content, self.body)
        self.assertEqual(response["Cache-Control"], "private, no-store")
        request = self.requests[0]
        self.assertEqual(json.loads(request.content), payload)
        claims = jwt.decode(
            request.headers["x-internal-auth"],
            settings.AI_SERVICE_SECRET,
            algorithms=["HS256"],
        )
        self.assertEqual(claims["user_id"], str(self.user.pk))
        self.assertEqual(set(claims), {"user_id", "iat", "exp"})
        self.assertEqual(claims["exp"] - claims["iat"], 60)
        self.assertNotIn("authorization", request.headers)
        self.assertNotIn("cookie", request.headers)
        self.assertNotEqual(request.headers["x-internal-auth"], "forged")

    def test_interaction_defaults_and_omitted_fields_are_left_to_the_ai_service(self):
        payload = {"tmdb_id": 550, "action": "view"}
        response = self.client.post(reverse("ai-interaction"), payload, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(json.loads(self.requests[0].content), payload)

    def test_upstream_supported_interaction_actions_are_not_renamed(self):
        actions = (
            "view",
            "like",
            "dislike",
            "watchlist",
            "rate",
            "search_query",
            "removed_watchlist",
            "liked_review",
            "downvote_comment",
            "edit_review",
            "delete_review",
            "comment",
        )
        for action in actions:
            with self.subTest(action=action):
                payload = {
                    "tmdb_id": 550,
                    "content_type": "tv",
                    "action": action,
                    "rating_value": 8.0 if action == "rate" else None,
                }
                response = self.client.post(
                    reverse("ai-interaction"), payload, format="json"
                )
                self.assertEqual(response.status_code, 200)
                self.assertEqual(json.loads(self.requests[-1].content), payload)

    def test_private_routes_require_authentication_before_contacting_upstream(self):
        self.client.force_authenticate(None)
        for method, route in (
            ("post", "interactions"),
            ("get", "recommend/for-you"),
            ("post", "data/import"),
            ("get", "data/export"),
            ("get", "analytics/catalog"),
            ("get", "analytics/catalog/export"),
            ("get", "analytics/operations"),
            ("get", "analytics/overview"),
            ("get", "analytics/users/me"),
        ):
            for suffix in ("", "/"):
                with self.subTest(route=route, suffix=suffix):
                    response = getattr(self.client, method)(
                        f"/api/v1/ai/{route}{suffix}"
                    )
                    self.assertEqual(response.status_code, 401)
        self.assertEqual(self.requests, [])

    def test_public_recommendation_routes_do_not_forward_a_forged_internal_token(self):
        self.client.force_authenticate(None)
        for route, payload in (
            ("ai-by-description", {"tmdb_id": 550}),
            ("ai-by-cast", {"tmdb_id": 550}),
            ("ai-by-covers", {"items": [{"tmdb_id": 550}]}),
        ):
            with self.subTest(route=route):
                response = self.client.post(
                    reverse(route),
                    payload,
                    format="json",
                    HTTP_X_INTERNAL_AUTH="forged",
                )
                self.assertEqual(response.status_code, 200)
                self.assertNotIn("x-internal-auth", self.requests[-1].headers)

    def test_invalid_recommendations_queries_and_interactions_are_rejected_locally(
        self,
    ):
        for route, payload in (
            ("ai-interaction", {"tmdb_id": 0, "action": "view"}),
            ("ai-interaction", {"tmdb_id": 550, "action": "rate"}),
            ("ai-interaction", {"tmdb_id": 550, "action": "view", "rating_value": 5}),
            ("ai-interaction", {"tmdb_id": 550, "action": "unknown"}),
            ("ai-by-description", {"tmdb_id": -1}),
            ("ai-by-cast", {"tmdb_id": 550, "content_type": "person"}),
            ("ai-by-covers", {"items": []}),
            (
                "ai-by-covers",
                {
                    "items": [
                        {"tmdb_id": 550},
                        {"tmdb_id": 550, "content_type": "movie"},
                    ]
                },
            ),
            ("ai-by-covers", {"items": [{"tmdb_id": i} for i in range(1, 5)]}),
        ):
            with self.subTest(route=route, payload=payload):
                self.assertEqual(
                    self.client.post(
                        reverse(route), payload, format="json"
                    ).status_code,
                    400,
                )
        for query in ("limit=0", "limit=51", "offset=-1", "limit=invalid"):
            with self.subTest(query=query):
                self.assertEqual(
                    self.client.get(f"{reverse('ai-for-you')}?{query}").status_code, 400
                )
        self.assertEqual(self.requests, [])

    def test_nonfinite_ratings_are_rejected(self):
        for value in (float("nan"), float("inf"), -float("inf")):
            with self.subTest(value=value):
                serializer = AIInteractionRequestSerializer(
                    data={"tmdb_id": 550, "action": "rate", "rating_value": value}
                )
                self.assertFalse(serializer.is_valid())

    def test_repeated_query_parameters_are_not_collapsed(self):
        response = self.client.get(
            f"{reverse('ai-for-you')}?limit=2&tag=movie&tag=tv&user_id=untrusted"
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.requests[0].url.params.get_list("tag"), ["movie", "tv"])
        self.assertEqual(self.requests[0].url.params["user_id"], "untrusted")

    def test_json_import_preserves_the_complete_existing_body(self):
        payload = {
            "user_id": "untrusted",
            "interactions": [{"action": "rate", "rating_value": 8.0}],
            "conversations": [],
        }
        response = self.client.post(
            f"{reverse('ai-data-import')}?format=json", payload, format="json"
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(json.loads(self.requests[0].content), payload)
        self.assertEqual(self.requests[0].url.params["format"], "json")

    def test_csv_xml_and_multipart_import_bytes_are_not_transformed(self):
        for content_type, body, file_format in (
            ("text/csv; charset=utf-8", b"tmdb_id,action\r\n550,view\r\n", "csv"),
            ("application/xml", b"<data><interactions/></data>", "xml"),
        ):
            with self.subTest(content_type=content_type):
                response = self.client.post(
                    f"{reverse('ai-data-import')}?format={file_format}",
                    body,
                    content_type=content_type,
                )
                self.assertEqual(response.status_code, 200)
                self.assertEqual(self.requests[-1].content, body)
                self.assertEqual(
                    self.requests[-1].headers["content-type"], content_type
                )
        factory = APIRequestFactory()
        request = factory.post(
            reverse("ai-data-import"),
            {
                "file": SimpleUploadedFile(
                    "data.csv", b"a,b\n1,2\n", content_type="text/csv"
                )
            },
            format="multipart",
        )
        raw = request.body
        force_authenticate(request, self.user)
        from apps.ai_gateway.views import ai_data_import

        response = ai_data_import(request)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.requests[-1].content, raw)
        self.assertIn("boundary=", self.requests[-1].headers["content-type"])

    def test_download_format_and_safe_headers_are_preserved(self):
        self.body = b"tmdb_id,action\n550,view\n"
        self.headers = {
            "content-type": "text/csv; charset=utf-8",
            "content-disposition": 'attachment; filename="data.csv"',
            "retry-after": "30",
            "set-cookie": "internal=secret",
            "server": "internal-host",
        }
        response = self.client.get(
            f"{reverse('ai-data-export')}?format=csv", HTTP_ACCEPT="text/csv"
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content, self.body)
        self.assertEqual(
            response["Content-Disposition"], self.headers["content-disposition"]
        )
        self.assertEqual(response["Retry-After"], "30")
        self.assertEqual(response["Content-Type"], "text/csv; charset=utf-8")
        self.assertNotIn("Set-Cookie", response)
        self.assertNotIn("Server", response)

    def test_upstream_rejection_status_and_body_are_preserved(self):
        self.status = 422
        self.body = b'{"detail":[{"msg":"upstream validation"}]}'
        response = self.client.post(
            reverse("ai-interaction"), {"tmdb_id": 550, "action": "view"}, format="json"
        )
        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.content, self.body)

    def test_unknown_or_unsafe_paths_never_contact_upstream(self):
        for route in (
            "unknown",
            "recommend/../analytics/operations",
            "data//export",
            "data/%2e%2e/export",
            "data\\export",
        ):
            with self.subTest(route=route):
                with self.assertRaises(AIGatewayError) as error:
                    AIProxyService.resolve(route, "GET", self.user)
                self.assertEqual(error.exception.status_code, 404)
        self.assertEqual(self.client.get("/api/v1/ai/unknown/").status_code, 404)
        self.assertEqual(self.client.delete(reverse("ai-interaction")).status_code, 405)
        self.assertEqual(self.requests, [])

    def test_cookie_authenticated_interactions_enforce_csrf(self):
        browser = APIClient(enforce_csrf_checks=True)
        browser.cookies["access-token"] = str(AccessToken.for_user(self.user))
        payload = {"tmdb_id": 550, "action": "view"}
        self.assertEqual(
            browser.post(reverse("ai-interaction"), payload, format="json").status_code,
            403,
        )
        self.assertEqual(self.requests, [])
        browser.get(reverse("ai-for-you"))
        token = browser.cookies["csrftoken"].value
        response = browser.post(
            reverse("ai-interaction"), payload, format="json", HTTP_X_CSRFTOKEN=token
        )
        self.assertEqual(response.status_code, 200)


class AsyncEventSource(httpx.AsyncByteStream):
    def __init__(self, *, failure=False):
        self.first_sent = asyncio.Event()
        self.release = asyncio.Event()
        self.waiting = asyncio.Event()
        self.closed = asyncio.Event()
        self.failure = failure

    async def __aiter__(self):
        self.first_sent.set()
        yield b'event: conversation_id\ndata: {"conversation_id":"known"}\n\n'
        self.waiting.set()
        await self.release.wait()
        if self.failure:
            raise httpx.ReadError("internal stream secret")
        yield b'event: message\ndata: {"token":"hello"}\n\n'

    async def aclose(self):
        self.closed.set()


class AsyncChatTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="async-chat-owner")
        self.token = str(AccessToken.for_user(self.user))
        self.enterContext(
            patch.object(AIClient, "request", return_value=httpx.Response(200, json={}))
        )

    async def relay(self, request):
        return await sync_to_async(ai_chat_relay, thread_sensitive=True)(request)

    async def close_response(self, response):
        with patch("django.http.response.signals.request_finished.send"):
            await sync_to_async(response.close, thread_sensitive=True)()

    def request(self, payload=None):
        request = AsyncRequestFactory().post(
            reverse("ai-chat"),
            json.dumps(payload or {"message": "hello"}),
            content_type="application/json",
            headers={"accept": "text/event-stream"},
        )
        force_authenticate(request, self.user)
        return request

    async def test_asgi_stream_yields_before_the_upstream_completes(self):
        source = AsyncEventSource()
        captured = []
        upstream_loops = []

        def receive(request):
            captured.append(request)
            upstream_loops.append(asyncio.get_running_loop())
            return httpx.Response(
                200, headers={"content-type": "text/event-stream"}, stream=source
            )

        client = httpx.AsyncClient
        with patch(
            "apps.ai_gateway.client.httpx.AsyncClient",
            side_effect=lambda **kwargs: client(
                transport=httpx.MockTransport(receive), **kwargs
            ),
        ):
            response = await self.relay(self.request())
            self.assertTrue(response.is_async)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response["Cache-Control"], "no-store")
            self.assertEqual(response["X-Accel-Buffering"], "no")
            chunks = aiter(response)
            first = await asyncio.wait_for(anext(chunks), timeout=1)
            self.assertIn(b"event: conversation_id", first)
            self.assertFalse(source.release.is_set())
            self.assertFalse(source.closed.is_set())
            source.release.set()
            remaining = b"".join([chunk async for chunk in chunks])
            self.assertEqual(remaining, b'event: message\ndata: {"token":"hello"}\n\n')
            self.assertTrue(source.closed.is_set())
            claims = jwt.decode(
                captured[0].headers["x-internal-auth"],
                settings.AI_SERVICE_SECRET,
                algorithms=["HS256"],
            )
            self.assertEqual(claims["user_id"], str(self.user.pk))
            self.assertEqual(upstream_loops, [asyncio.get_running_loop()])
            await self.close_response(response)

    async def test_cancellation_closes_the_upstream_stream_and_client(self):
        source = AsyncEventSource()
        upstream_client = httpx.AsyncClient(
            transport=httpx.MockTransport(
                lambda request: httpx.Response(
                    200, headers={"content-type": "text/event-stream"}, stream=source
                )
            )
        )
        with patch(
            "apps.ai_gateway.client.httpx.AsyncClient", return_value=upstream_client
        ):
            stream = await AIChatService.aopen(self.user.pk, {"message": "hello"})
            iterator = aiter(stream)
            await anext(iterator)
            pending = asyncio.create_task(anext(iterator))
            await asyncio.wait_for(source.waiting.wait(), timeout=1)
            pending.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await pending
            await iterator.aclose()
            await stream.aclose()
        self.assertTrue(source.closed.is_set())
        self.assertTrue(upstream_client.is_closed)

    async def test_response_closed_before_iteration_also_closes_upstream(self):
        source = AsyncEventSource()
        upstream_client = httpx.AsyncClient(
            transport=httpx.MockTransport(
                lambda request: httpx.Response(
                    200, headers={"content-type": "text/event-stream"}, stream=source
                )
            )
        )
        with patch(
            "apps.ai_gateway.client.httpx.AsyncClient", return_value=upstream_client
        ):
            response = await self.relay(self.request())
            self.assertFalse(source.first_sent.is_set())
            await self.close_response(response)
        self.assertTrue(source.closed.is_set())
        self.assertTrue(upstream_client.is_closed)

    async def test_response_construction_failure_closes_the_opened_stream(self):
        stream = Mock(aclose=AsyncMock())
        with (
            patch.object(AIChatService, "aopen", return_value=stream),
            patch(
                "apps.ai_gateway.views.StreamingHttpResponse",
                side_effect=RuntimeError("internal"),
            ),
        ):
            response = await self.relay(self.request())
        self.assertEqual(response.status_code, 500)
        stream.aclose.assert_awaited_once()

    async def test_compressed_upstream_sse_is_forwarded_as_decoded_events(self):
        event = b'event: message\ndata: {"token":"hello"}\n\n'
        upstream_client = httpx.AsyncClient(
            transport=httpx.MockTransport(
                lambda request: httpx.Response(
                    200,
                    headers={
                        "content-type": "text/event-stream",
                        "content-encoding": "gzip",
                    },
                    content=gzip.compress(event),
                )
            )
        )
        with patch(
            "apps.ai_gateway.client.httpx.AsyncClient", return_value=upstream_client
        ):
            response = await self.relay(self.request())
            received = b"".join([chunk async for chunk in response])
            await self.close_response(response)
        self.assertEqual(received, event)
        self.assertNotIn("Content-Encoding", response)

    async def test_midstream_failure_closes_cleanly_without_inventing_events(self):
        source = AsyncEventSource(failure=True)
        source.release.set()
        upstream_client = httpx.AsyncClient(
            transport=httpx.MockTransport(
                lambda request: httpx.Response(
                    200, headers={"content-type": "text/event-stream"}, stream=source
                )
            )
        )
        with (
            patch(
                "apps.ai_gateway.client.httpx.AsyncClient", return_value=upstream_client
            ),
            patch("apps.ai_gateway.services.chat.logger") as logger,
        ):
            response = await self.relay(self.request())
            data = b"".join([chunk async for chunk in response])
            await self.close_response(response)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            data, b'event: conversation_id\ndata: {"conversation_id":"known"}\n\n'
        )
        self.assertNotIn(b"secret", data)
        self.assertNotIn("secret", str(logger.error.call_args))
        self.assertTrue(upstream_client.is_closed)

    async def test_handshake_failures_are_safe_and_close_the_client(self):
        for error in (
            httpx.ConnectError("internal host secret"),
            asyncio.CancelledError(),
        ):
            client = Mock()
            client.build_request.return_value = httpx.Request(
                "POST", "https://ai.invalid/ai/chat"
            )
            client.send = AsyncMock(side_effect=error)
            client.aclose = AsyncMock()
            with (
                self.subTest(error=type(error).__name__),
                patch("apps.ai_gateway.client.httpx.AsyncClient", return_value=client),
            ):
                if isinstance(error, asyncio.CancelledError):
                    with self.assertRaises(asyncio.CancelledError):
                        await self.relay(self.request())
                else:
                    response = await self.relay(self.request())
                    self.assertEqual(response.status_code, 502)
                    self.assertNotIn(b"internal host", response.content)
                client.aclose.assert_awaited_once()

    async def test_non_sse_errors_and_rate_limits_do_not_commit_stream_headers(self):
        for status, content_type, expected in (
            (500, "application/json", 502),
            (200, "application/json", 502),
            (429, "application/json", 429),
        ):
            upstream_client = httpx.AsyncClient(
                transport=httpx.MockTransport(
                    lambda request: httpx.Response(
                        status,
                        headers={"content-type": content_type, "retry-after": "45"},
                        content=b'{"detail":"internal secret"}',
                    )
                )
            )
            with (
                self.subTest(status=status, content_type=content_type),
                patch(
                    "apps.ai_gateway.client.httpx.AsyncClient",
                    return_value=upstream_client,
                ),
            ):
                response = await self.relay(self.request())
                self.assertEqual(response.status_code, expected)
                self.assertFalse(response.streaming)
                self.assertNotIn(b"internal secret", response.content)
                self.assertTrue(upstream_client.is_closed)
                if expected == 429:
                    self.assertEqual(response["Retry-After"], "45")

    async def test_invalid_chat_bodies_are_rejected_without_opening_upstream(self):
        with patch.object(AIChatService, "aopen") as upstream:
            for payload in (
                {},
                {"message": " "},
                {"message": "hi", "conversation_id": "invalid"},
                ["hello"],
            ):
                with self.subTest(payload=payload):
                    request = AsyncRequestFactory().post(
                        reverse("ai-chat"),
                        json.dumps(payload),
                        content_type="application/json",
                    )
                    force_authenticate(request, self.user)
                    response = await self.relay(request)
                    self.assertEqual(response.status_code, 400)
        upstream.assert_not_called()

    async def test_real_middleware_enforces_chat_authentication_and_cookie_csrf(self):
        browser = AsyncClient(enforce_csrf_checks=True)
        url = reverse("ai-chat")
        payload = json.dumps({"message": "hello"})
        with patch.object(
            AIChatService, "aopen", side_effect=AIGatewayError()
        ) as upstream:
            response = await browser.post(
                url,
                payload,
                content_type="application/json",
                headers={"accept": "text/event-stream"},
            )
            self.assertEqual(response.status_code, 401)
            browser.cookies["access-token"] = self.token
            response = await browser.post(url, payload, content_type="application/json")
            self.assertEqual(response.status_code, 403)
            upstream.assert_not_called()
            await browser.get(reverse("ai-for-you"))
            csrf = browser.cookies["csrftoken"].value
            response = await browser.post(
                url,
                payload,
                content_type="application/json",
                headers={"x-csrftoken": csrf, "accept": "text/event-stream"},
            )
            self.assertEqual(response.status_code, 502)
            upstream.assert_awaited_once()


class ChatASGILifecycleTests(TransactionTestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="asgi-chat-owner")
        self.token = str(AccessToken.for_user(self.user))

    def communicator(self, body):
        return ApplicationCommunicator(
            get_asgi_application(),
            {
                "type": "http",
                "asgi": {"version": "3.0"},
                "http_version": "1.1",
                "method": "POST",
                "scheme": "http",
                "path": "/api/v1/ai/chat/",
                "raw_path": b"/api/v1/ai/chat/",
                "query_string": b"",
                "headers": [
                    (b"host", b"testserver"),
                    (b"authorization", f"Bearer {self.token}".encode()),
                    (b"content-type", b"application/json"),
                    (b"content-length", str(len(body)).encode()),
                    (b"accept", b"text/event-stream"),
                ],
                "server": ("testserver", 80),
                "client": ("127.0.0.1", 1234),
            },
        )

    async def test_real_asgi_stream_is_incremental_and_closes_on_disconnect(self):
        source = AsyncEventSource()
        body = b'{"message":"hello"}'
        upstream_client = httpx.AsyncClient(
            transport=httpx.MockTransport(
                lambda request: httpx.Response(
                    200, headers={"content-type": "text/event-stream"}, stream=source
                )
            )
        )
        communicator = self.communicator(body)
        with patch(
            "apps.ai_gateway.client.httpx.AsyncClient", return_value=upstream_client
        ):
            try:
                await communicator.send_input(
                    {
                        "type": "http.request",
                        "body": body,
                        "more_body": False,
                    }
                )
                start = await communicator.receive_output(timeout=5)
                self.assertEqual(start["type"], "http.response.start")
                self.assertEqual(start["status"], 200)
                first = await communicator.receive_output(timeout=5)
                self.assertIn(b"event: conversation_id", first["body"])
                self.assertTrue(first["more_body"])
                self.assertFalse(source.release.is_set())
                await communicator.send_input({"type": "http.disconnect"})
                await communicator.wait(timeout=5)
                self.assertTrue(source.closed.is_set())
                self.assertTrue(upstream_client.is_closed)
            finally:
                communicator.stop()
                await upstream_client.aclose()

    async def test_disconnect_during_handshake_closes_the_upstream_client(self):
        started = asyncio.Event()
        release = asyncio.Event()

        async def handshake(*args, **kwargs):
            started.set()
            await release.wait()

        upstream_client = Mock()
        upstream_client.build_request.return_value = httpx.Request(
            "POST", "https://ai.invalid/ai/chat"
        )
        upstream_client.send = AsyncMock(side_effect=handshake)
        upstream_client.aclose = AsyncMock()
        body = b'{"message":"hello"}'
        communicator = self.communicator(body)
        with patch(
            "apps.ai_gateway.client.httpx.AsyncClient", return_value=upstream_client
        ):
            try:
                await communicator.send_input(
                    {"type": "http.request", "body": body, "more_body": False}
                )
                await asyncio.wait_for(started.wait(), timeout=5)
                await communicator.send_input({"type": "http.disconnect"})
                await communicator.wait(timeout=5)
                upstream_client.aclose.assert_awaited_once()
                self.assertFalse(release.is_set())
            finally:
                communicator.stop()


class ChatCleanupTests(SimpleTestCase):
    def test_chat_uses_standard_synchronous_drf_dispatch(self):
        self.assertFalse(iscoroutinefunction(ai_chat_relay))
        self.assertIs(ai_chat_relay.cls.dispatch, APIView.dispatch)

    def test_wsgi_response_can_be_closed_without_starting_iteration(self):
        client, upstream = Mock(), Mock()
        upstream.status_code = 200
        upstream.headers = {"content-type": "text/event-stream"}
        with patch.object(AIClient, "open_chat", return_value=(client, upstream)):
            stream = AIChatService.open("owner", {"message": "hello"})
        stream.close()
        stream.close()
        upstream.close.assert_called_once()
        client.close.assert_called_once()

    def test_wsgi_cleanup_still_closes_client_if_response_close_fails(self):
        client, upstream = Mock(), Mock()
        upstream.status_code = 200
        upstream.headers = {"content-type": "text/event-stream"}
        upstream.close.side_effect = OSError("close secret")
        with patch.object(AIClient, "open_chat", return_value=(client, upstream)):
            stream = AIChatService.open("owner", {"message": "hello"})
        with patch("apps.ai_gateway.services.chat.logger") as logger:
            stream.close()
        client.close.assert_called_once()
        self.assertNotIn("close secret", str(logger.error.call_args))

    def test_conversation_serializer_keeps_message_text_and_uuid_semantics(self):
        conversation_id = str(uuid.uuid4())
        for value, expected in (
            (conversation_id, conversation_id),
            ("", None),
            ("  ", None),
            (None, None),
        ):
            serializer = AIChatRequestSerializer(
                data={"message": "  keep this text  ", "conversation_id": value}
            )
            self.assertTrue(serializer.is_valid(), serializer.errors)
            self.assertEqual(
                serializer.validated_data,
                {"message": "  keep this text  ", "conversation_id": expected},
            )


class GatewaySchemaTests(SimpleTestCase):
    def test_all_supported_routes_document_the_real_wire_contracts(self):
        diagnostics = StringIO()
        with redirect_stderr(diagnostics):
            schema = SchemaGenerator(
                patterns=[path("api/v1/ai/", include("apps.ai_gateway.urls"))]
            ).get_schema(request=None, public=True)
        self.assertEqual(diagnostics.getvalue(), "")
        validate_schema(schema)
        paths = schema["paths"]
        self.assertEqual(len(paths), 13)
        self.assertNotIn("/api/v1/ai/{path}", paths)
        for route, operations in paths.items():
            self.assertEqual(len(operations), 1)
            operation = next(iter(operations.values()))
            self.assertEqual(operation["tags"], ["AI gateway"])
            self.assertTrue(operation["summary"])
            if "/recommend/by-" in route:
                self.assertIn({}, operation["security"])
            else:
                self.assertNotIn({}, operation["security"])
            if "get" in operations:
                self.assertNotIn("requestBody", operation)
        chat = paths["/api/v1/ai/chat/"]["post"]
        self.assertEqual(
            set(chat["responses"]["200"]["content"]), {"text/event-stream"}
        )
        components = schema["components"]["schemas"]
        self.assertEqual(components["AIChatRequest"]["required"], ["message"])
        self.assertEqual(
            components["AIChatRequest"]["properties"]["conversation_id"]["format"],
            "uuid",
        )
        interaction = paths["/api/v1/ai/interactions/"]["post"]
        response = interaction["responses"]["201"]["content"]["application/json"][
            "schema"
        ]
        self.assertEqual(
            response, {"$ref": "#/components/schemas/AIInteractionResponse"}
        )
        self.assertEqual(
            set(components["AIInteractionResponse"]["properties"]),
            {"status", "interaction_id"},
        )
        formats = paths["/api/v1/ai/data/export/"]["get"]["responses"]["200"]["content"]
        self.assertEqual(
            set(formats), {"application/json", "text/csv", "application/xml"}
        )
        self.assertTrue(
            all(value["schema"]["format"] == "binary" for value in formats.values())
        )
