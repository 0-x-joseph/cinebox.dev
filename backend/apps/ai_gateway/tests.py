from datetime import date
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from rest_framework.test import APIRequestFactory, force_authenticate

from apps.activity.choices import EventType
from apps.activity.models import Activity
from apps.ai_gateway.mappers import activity_to_interaction
from apps.ai_gateway.models import Interaction
from apps.ai_gateway.serializers import InteractionSerializer
from apps.ai_gateway.tasks import deliver_user_batch, drain_outbox
from apps.ai_gateway.views import ai_proxy_view
from apps.media.models import Media

User = get_user_model()
_NO_USER = object()


def _make_media(tmdb_id=550, media_type="movie"):
    return Media.objects.create(
        tmdb_id=tmdb_id,
        media_type=media_type,
        title="Fight Club",
        overview="An insomniac and a soap maker start a club.",
        poster_path="https://example.com/poster.jpg",
        backdrop_path="https://example.com/backdrop.jpg",
        release_date=date(1999, 10, 15),
        vote_average=8.4,
    )


class InteractionModelTests(TestCase):
    def test_defaults(self):
        interaction = Interaction.objects.create(
            user_id="1",
            tmdb_id=550,
            content_type=Interaction.ContentType.MOVIE,
            action=Interaction.Action.VIEW,
        )
        self.assertFalse(interaction.delivered)
        self.assertEqual(interaction.attempts, 0)
        self.assertIsNone(interaction.rating_value)
        self.assertIsNotNone(interaction.timestamp)

    def test_string_representation(self):
        interaction = Interaction.objects.create(
            user_id="1",
            tmdb_id=550,
            content_type=Interaction.ContentType.MOVIE,
            action=Interaction.Action.VIEW,
        )
        self.assertIn("view", str(interaction))
        self.assertIn("550", str(interaction))

    def test_analytics_actions_support(self):
        actions = [
            Interaction.Action.SEARCH_QUERY,
            Interaction.Action.REMOVED_WATCHLIST,
        ]
        for action in actions:
            item = Interaction.objects.create(
                user_id="1",
                tmdb_id=550,
                content_type=Interaction.ContentType.MOVIE,
                action=action,
            )
            self.assertEqual(item.action, action)


class MapperTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="alice", password="pw12345")
        self.media = _make_media()
        self.tv = _make_media(tmdb_id=1396, media_type="tv")

    def _activity(self, event_type, properties=None, user=_NO_USER):
        if user is _NO_USER:
            user = self.user
        return Activity.objects.create(
            user=user, event_type=event_type, properties=properties or {}
        )

    def test_movie_view_maps_to_view_action(self):
        activity = self._activity(
            EventType.MOVIE_VIEW, {"tmdb_id": self.media.tmdb_id, "media_type": "movie"}
        )
        event = activity_to_interaction(activity)
        self.assertEqual(
            event,
            {
                "user_id": str(self.user.id),
                "tmdb_id": self.media.tmdb_id,
                "content_type": "movie",
                "action": "view",
                "rating_value": None,
            },
        )

    def test_tv_view_maps_to_view_action(self):
        activity = self._activity(
            EventType.TV_VIEW, {"tmdb_id": self.tv.tmdb_id, "media_type": "tv"}
        )
        event = activity_to_interaction(activity)
        self.assertEqual(event["action"], "view")
        self.assertEqual(event["content_type"], "tv")

    def test_media_rated_maps_to_rate_with_scaled_rating(self):
        activity = self._activity(
            EventType.MEDIA_RATED,
            {"media_id": self.media.pk, "rating": 4.0},
        )
        event = activity_to_interaction(activity)
        self.assertEqual(event["action"], "rate")
        self.assertEqual(event["tmdb_id"], self.media.tmdb_id)
        self.assertEqual(event["content_type"], "movie")
        self.assertEqual(event["rating_value"], 8.0)

    def test_like_reaction_maps_to_like_action(self):
        activity = self._activity(
            EventType.LIKE,
            {"media_id": self.media.pk},
        )
        event = activity_to_interaction(activity)
        self.assertIsNotNone(event)
        self.assertEqual(event["action"], "like")
        self.assertEqual(event["tmdb_id"], self.media.tmdb_id)
        self.assertEqual(event["content_type"], "movie")
        self.assertIsNone(event["rating_value"])

    def test_dislike_reaction_maps_to_dislike_action(self):
        activity = self._activity(
            EventType.DISLIKE,
            {"media_id": self.tv.pk},
        )
        event = activity_to_interaction(activity)
        self.assertIsNotNone(event)
        self.assertEqual(event["action"], "dislike")
        self.assertEqual(event["tmdb_id"], self.tv.tmdb_id)
        self.assertEqual(event["content_type"], "tv")
        self.assertIsNone(event["rating_value"])

    def test_removed_watchlist_maps_to_action(self):
        activity = self._activity(
            EventType.WATCHLIST_DELETED,
            {"tmdb_id": self.media.tmdb_id, "media_type": "movie"},
        )
        event = activity_to_interaction(activity)
        self.assertIsNotNone(event)
        self.assertEqual(event["action"], "removed_watchlist")
        self.assertEqual(event["tmdb_id"], self.media.tmdb_id)
        self.assertEqual(event["content_type"], "movie")

    def test_watchlist_item_added_maps_to_watchlist_action(self):
        activity = self._activity(
            EventType.WATCHLIST_ITEM_ADDED,
            {"media_id": self.media.pk, "status": "plan_to_watch"},
        )
        event = activity_to_interaction(activity)
        self.assertIsNotNone(event)
        self.assertEqual(event["action"], "watchlist")
        self.assertEqual(event["tmdb_id"], self.media.tmdb_id)
        self.assertEqual(event["content_type"], "movie")
        self.assertIsNone(event["rating_value"])

    def test_watchlist_item_removed_maps_to_removed_watchlist_action(self):
        activity = self._activity(
            EventType.WATCHLIST_ITEM_REMOVED,
            {"media_id": self.media.pk, "watchlist_id": [1]},
        )
        event = activity_to_interaction(activity)
        self.assertIsNotNone(event)
        self.assertEqual(event["action"], "removed_watchlist")
        self.assertEqual(event["tmdb_id"], self.media.tmdb_id)
        self.assertEqual(event["content_type"], "movie")
        self.assertIsNone(event["rating_value"])

    def test_unmapped_event_returns_none(self):
        activity = self._activity(EventType.PAGE_VIEW, {"url": "/movies"})
        self.assertIsNone(activity_to_interaction(activity))

    def test_anonymous_user_returns_none(self):
        activity = self._activity(
            EventType.MOVIE_VIEW,
            {"tmdb_id": self.media.tmdb_id, "media_type": "movie"},
            user=None,
        )
        self.assertIsNone(activity_to_interaction(activity))

    def test_missing_tmdb_id_returns_none(self):
        activity = self._activity(EventType.MOVIE_VIEW, {})
        self.assertIsNone(activity_to_interaction(activity))


class InteractionSerializerTests(TestCase):
    def test_valid_rate(self):
        serializer = InteractionSerializer(
            data={
                "user_id": "1",
                "tmdb_id": 550,
                "content_type": "movie",
                "action": "rate",
                "rating_value": 8.0,
            }
        )
        self.assertTrue(serializer.is_valid(), serializer.errors)

    def test_rate_requires_rating_value(self):
        serializer = InteractionSerializer(
            data={
                "user_id": "1",
                "tmdb_id": 550,
                "content_type": "movie",
                "action": "rate",
                "rating_value": None,
            }
        )
        self.assertFalse(serializer.is_valid())

    def test_non_rate_rejects_rating_value(self):
        serializer = InteractionSerializer(
            data={
                "user_id": "1",
                "tmdb_id": 550,
                "content_type": "movie",
                "action": "view",
                "rating_value": 7.0,
            }
        )
        self.assertFalse(serializer.is_valid())

    def test_rating_out_of_range(self):
        serializer = InteractionSerializer(
            data={
                "user_id": "1",
                "tmdb_id": 550,
                "content_type": "movie",
                "action": "rate",
                "rating_value": 11.0,
            }
        )
        self.assertFalse(serializer.is_valid())

    def test_valid_view_without_rating(self):
        serializer = InteractionSerializer(
            data={
                "user_id": "1",
                "tmdb_id": 550,
                "content_type": "movie",
                "action": "view",
            }
        )
        self.assertTrue(serializer.is_valid(), serializer.errors)

    def test_analytics_actions_without_rating(self):
        actions = [
            "search_query",
            "removed_watchlist",
        ]
        for action in actions:
            serializer = InteractionSerializer(
                data={
                    "user_id": "1",
                    "tmdb_id": 550,
                    "content_type": "movie",
                    "action": action,
                }
            )
            self.assertTrue(serializer.is_valid(), serializer.errors)


class EnqueueSignalTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="alice", password="pw12345")
        self.media = _make_media()

    def test_activity_create_enqueues_interaction(self):
        Activity.objects.create(
            user=self.user,
            event_type=EventType.MOVIE_VIEW,
            properties={"tmdb_id": self.media.tmdb_id, "media_type": "movie"},
        )
        self.assertEqual(Interaction.objects.count(), 1)
        interaction = Interaction.objects.get()
        self.assertEqual(interaction.tmdb_id, self.media.tmdb_id)
        self.assertEqual(interaction.action, Interaction.Action.VIEW)
        self.assertFalse(interaction.delivered)

    def test_unmapped_activity_is_not_enqueued(self):
        Activity.objects.create(
            user=self.user, event_type=EventType.SEARCH_QUERY, properties={"query": "x"}
        )
        self.assertEqual(Interaction.objects.count(), 0)

    def test_anonymous_activity_is_not_enqueued(self):
        Activity.objects.create(
            user=None,
            event_type=EventType.MOVIE_VIEW,
            properties={"tmdb_id": self.media.tmdb_id, "media_type": "movie"},
        )
        self.assertEqual(Interaction.objects.count(), 0)

    def test_activity_update_does_not_enqueue_twice(self):
        activity = Activity.objects.create(
            user=self.user,
            event_type=EventType.MOVIE_VIEW,
            properties={"tmdb_id": self.media.tmdb_id, "media_type": "movie"},
        )
        activity.properties = {
            "tmdb_id": self.media.tmdb_id,
            "media_type": "movie",
            "extra": 1,
        }
        activity.save()
        self.assertEqual(Interaction.objects.count(), 1)

    def test_watchlist_item_added_enqueues_interaction(self):
        Activity.objects.create(
            user=self.user,
            event_type=EventType.WATCHLIST_ITEM_ADDED,
            properties={"media_id": self.media.pk, "status": "plan_to_watch"},
        )
        self.assertEqual(Interaction.objects.count(), 1)
        interaction = Interaction.objects.get()
        self.assertEqual(interaction.tmdb_id, self.media.tmdb_id)
        self.assertEqual(interaction.action, Interaction.Action.WATCHLIST)
        self.assertFalse(interaction.delivered)

    def test_watchlist_item_removed_enqueues_interaction(self):
        Activity.objects.create(
            user=self.user,
            event_type=EventType.WATCHLIST_ITEM_REMOVED,
            properties={"media_id": self.media.pk, "watchlist_id": [1]},
        )
        self.assertEqual(Interaction.objects.count(), 1)
        interaction = Interaction.objects.get()
        self.assertEqual(interaction.tmdb_id, self.media.tmdb_id)
        self.assertEqual(interaction.action, Interaction.Action.REMOVED_WATCHLIST)
        self.assertFalse(interaction.delivered)


@override_settings(CELERY_TASK_ALWAYS_EAGER=True, CELERY_TASK_EAGER_PROPAGATES=True)
class TaskTests(TestCase):
    def setUp(self):
        self.user_a = User.objects.create_user(username="alice", password="pw12345")
        self.user_b = User.objects.create_user(username="bob", password="pw12345")

    def _interaction(self, user, action=Interaction.Action.VIEW, tmdb_id=550):
        return Interaction.objects.create(
            user_id=str(user.id),
            tmdb_id=tmdb_id,
            content_type=Interaction.ContentType.MOVIE,
            action=action,
            rating_value=None,
        )

    @mock.patch("apps.ai_gateway.client.AIClient.bulk_forward_interactions")
    def test_deliver_user_batch_marks_delivered(self, mock_forward):
        interaction = self._interaction(self.user_a)

        result = deliver_user_batch.run(str(self.user_a.id), [interaction.id])

        mock_forward.assert_called_once()
        payload = mock_forward.call_args.args[1]
        self.assertEqual(len(payload), 1)
        self.assertEqual(payload[0]["tmdb_id"], 550)
        self.assertEqual(payload[0]["action"], "view")
        self.assertEqual(payload[0]["rating_value"], None)
        interaction.refresh_from_db()
        self.assertTrue(interaction.delivered)
        self.assertEqual(result["status"], "delivered")

    @mock.patch("apps.ai_gateway.client.AIClient.bulk_forward_interactions")
    def test_deliver_user_batch_failure_increments_attempts(self, mock_forward):
        interaction = self._interaction(self.user_a)
        mock_forward.side_effect = Exception("AI down")

        with self.assertRaises(Exception):
            deliver_user_batch.run(str(self.user_a.id), [interaction.id])

        interaction.refresh_from_db()
        self.assertFalse(interaction.delivered)
        self.assertEqual(interaction.attempts, 1)

    @mock.patch("apps.ai_gateway.tasks.deliver_user_batch.delay")
    def test_drain_outbox_groups_by_user(self, mock_delay):
        _a1 = self._interaction(self.user_a)
        _a2 = self._interaction(self.user_a, tmdb_id=603)
        _b1 = self._interaction(self.user_b, tmdb_id=603)

        with self.captureOnCommitCallbacks(execute=True):
            result = drain_outbox.run()

        self.assertEqual(result["dispatched"], 3)
        calls = {call.args[0]: call.args[1] for call in mock_delay.call_args_list}
        self.assertEqual(set(calls.keys()), {str(self.user_a.id), str(self.user_b.id)})
        self.assertEqual(len(calls[str(self.user_a.id)]), 2)
        self.assertEqual(len(calls[str(self.user_b.id)]), 1)

    @mock.patch("apps.ai_gateway.tasks.deliver_user_batch.delay")
    def test_drain_outbox_skips_delivered(self, mock_delay):
        delivered = self._interaction(self.user_a)
        delivered.delivered = True
        delivered.save()

        result = drain_outbox.run()

        self.assertEqual(result["dispatched"], 0)
        mock_delay.assert_not_called()


class ProxyViewTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="alice", password="pw12345")
        from rest_framework_simplejwt.tokens import AccessToken

        self.factory = APIRequestFactory(
            HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(self.user)}"
        )

    def test_analytics_endpoint_requires_authentication(self):
        request = self.factory.get("/api/ai/analytics/users/me/")
        request.META.pop("HTTP_AUTHORIZATION")
        response = ai_proxy_view(request, path="analytics/users/me/")
        self.assertEqual(response.status_code, 401)
        self.assertIn("Authentication required", response.content.decode("utf-8"))

    @mock.patch("httpx.Client.request")
    def test_analytics_endpoint_authenticated_injects_token(self, mock_request):
        mock_response = mock.MagicMock()
        mock_response.status_code = 200
        mock_response.content = b'{"taste_persona": "Sci-Fi Visionary"}'
        mock_response.headers = {"content-type": "application/json"}
        mock_request.return_value = mock_response

        request = self.factory.get("/api/ai/analytics/users/me/")
        force_authenticate(request, user=self.user)
        response = ai_proxy_view(request, path="analytics/users/me/")

        self.assertEqual(response.status_code, 200)
        mock_request.assert_called_once()
        headers = mock_request.call_args.kwargs["headers"]
        self.assertIn("X-Internal-Auth", headers)
        self.assertTrue(len(headers["X-Internal-Auth"]) > 20)

    @mock.patch("httpx.Client.request")
    def test_json_post_forwards_parsed_body(self, mock_request):
        """JSON goes through request.data, re-serialized by httpx."""
        mock_response = mock.MagicMock()
        mock_response.status_code = 200
        mock_response.content = b'{"ok": true}'
        mock_response.headers = {"content-type": "application/json"}
        mock_request.return_value = mock_response

        request = self.factory.post(
            "/api/ai/data/import/", {"hello": "world"}, format="json"
        )
        response = ai_proxy_view(request, path="data/import/")

        self.assertEqual(response.status_code, 200)
        kwargs = mock_request.call_args.kwargs
        self.assertEqual(kwargs["json"], {"hello": "world"})
        self.assertNotIn("content", kwargs)

    @mock.patch("httpx.Client.request")
    def test_json_with_charset_uses_parsed_body(self, mock_request):
        """request.content_type keeps parameters ("; charset=utf-8"), so an
        exact == comparison would misroute this to the raw branch."""
        mock_response = mock.MagicMock()
        mock_response.status_code = 200
        mock_response.content = b'{"ok": true}'
        mock_response.headers = {"content-type": "application/json"}
        mock_request.return_value = mock_response

        request = self.factory.post(
            "/api/ai/data/import/",
            '{"hello": "world"}',
            content_type="application/json; charset=utf-8",
        )
        response = ai_proxy_view(request, path="data/import/")

        self.assertEqual(response.status_code, 200)
        kwargs = mock_request.call_args.kwargs
        self.assertEqual(kwargs["json"], {"hello": "world"})
        self.assertNotIn("content", kwargs)

    @mock.patch("httpx.Client.request")
    def test_json_array_is_forwarded(self, mock_request):
        mock_response = mock.MagicMock()
        mock_response.status_code = 200
        mock_response.content = b'{"ok": true}'
        mock_response.headers = {"content-type": "application/json"}
        mock_request.return_value = mock_response

        payload = [{"role": "user", "content": "hi"}]
        request = self.factory.post("/api/ai/data/import/", payload, format="json")
        response = ai_proxy_view(request, path="data/import/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(mock_request.call_args.kwargs["json"], payload)

    @mock.patch("httpx.Client.request")
    def test_multipart_forwards_raw_bytes_identical(self, mock_request):
        """Non-JSON stays byte-identical, boundary included."""
        from django.core.files.uploadedfile import SimpleUploadedFile

        mock_response = mock.MagicMock()
        mock_response.status_code = 200
        mock_response.content = b'{"ok": true}'
        mock_response.headers = {"content-type": "application/json"}
        mock_request.return_value = mock_response

        request = self.factory.post(
            "/api/ai/data/import/",
            {
                "file": SimpleUploadedFile(
                    "a.csv", b"a,b\n1,2\n", content_type="text/csv"
                )
            },
            format="multipart",
        )
        raw_before = request.body
        response = ai_proxy_view(request, path="data/import/")

        self.assertEqual(response.status_code, 200)
        kwargs = mock_request.call_args.kwargs
        self.assertNotIn("json", kwargs)
        self.assertEqual(kwargs["content"], raw_before)
        headers = kwargs["headers"]
        self.assertIn("boundary=", headers["Content-Type"])

    @mock.patch("httpx.Client.request")
    def test_previously_parsed_json_body_is_forwarded(self, mock_request):
        """DRF 3.17.2 buffers JSON via request.body to enforce upload limits.

        A second Request wrapper can consequently re-read the original body;
        it must neither fail nor forward an empty payload. Keep upstream mocked
        so this regression never needs a running AI service.
        """
        from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
        from rest_framework.request import Request

        mock_response = mock.MagicMock()
        mock_response.status_code = 200
        mock_response.content = b'{"ok": true}'
        mock_response.headers = {"content-type": "application/json"}
        mock_request.return_value = mock_response

        wsgi_request = self.factory.post(
            "/api/ai/data/import/", {"hello": "world"}, format="json"
        )
        # Simulate an upstream parser touch on the same underlying request.
        _ = Request(
            wsgi_request, parsers=[JSONParser(), MultiPartParser(), FormParser()]
        ).data
        response = ai_proxy_view(wsgi_request, path="data/import/")
        self.assertEqual(response.status_code, 200)
        mock_request.assert_called_once()
        self.assertEqual(mock_request.call_args.kwargs["json"], {"hello": "world"})

    @mock.patch("httpx.Client.request")
    def test_empty_json_body_forwards_empty_object(self, mock_request):
        """DRF parses an empty JSON body to {} rather than raising, so it is
        forwarded as an empty object with no behavior change vs raw bytes."""
        mock_response = mock.MagicMock()
        mock_response.status_code = 200
        mock_response.content = b'{"ok": true}'
        mock_response.headers = {"content-type": "application/json"}
        mock_request.return_value = mock_response

        request = self.factory.post(
            "/api/ai/data/import/",
            "",
            content_type="application/json",
        )
        response = ai_proxy_view(request, path="data/import/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(mock_request.call_args.kwargs["json"], {})

    @mock.patch("httpx.Client.request")
    @mock.patch("apps.ai_gateway.services.proxy.logger")
    def test_upstream_failure_logs_path_and_error(self, mock_logger, mock_request):
        """A 502 without a server-side log is unactionable: connection refused
        and malformed bodies look identical. The proxy must log the exception
        with the endpoint that failed."""
        # NOTE: assertLogs cannot be used here -- settings disable all logging
        # under test (logging.disable(CRITICAL)), so the logger is mocked.
        mock_request.side_effect = ConnectionError("refused")

        request = self.factory.post(
            "/api/ai/recommend/by-covers/",
            {"items": [{"tmdb_id": 969681, "content_type": "movie"}]},
            format="json",
        )
        response = ai_proxy_view(request, path="recommend/by-covers/")

        self.assertEqual(response.status_code, 502)
        mock_logger.error.assert_called_once()
        args, kwargs = mock_logger.error.call_args
        self.assertEqual(args[0], "AI service proxy error")
        self.assertEqual(kwargs["extra"]["error.type"], "ConnectionError")
        self.assertEqual(kwargs["extra"]["ai_gateway.path"], "recommend/by-covers")
        self.assertEqual(kwargs["extra"]["ai_gateway.method"], "POST")

    @mock.patch("httpx.Client.request")
    @mock.patch("apps.ai_gateway.services.proxy.logger")
    def test_response_does_not_leak_upstream_error_detail(
        self, mock_logger, mock_request
    ):
        """The exception text carries internal host/port detail; it belongs in
        the log, not in the API response."""
        mock_request.side_effect = ConnectionError(
            "[Errno 111] Connection refused to host.docker.internal:8000"
        )
        user = User.objects.create_user(username="leakcheck", password="pw12345")

        request = self.factory.get("/api/ai/recommend/for-you")
        force_authenticate(request, user=user)
        response = ai_proxy_view(request, path="recommend/for-you")

        self.assertEqual(response.status_code, 502)
        body = response.content.decode()
        self.assertNotIn("Errno", body)
        self.assertNotIn("host.docker.internal", body)
        self.assertNotIn("8000", body)


class ChatRelayTests(TestCase):
    def setUp(self):
        self.factory = APIRequestFactory()
        self.user = User.objects.create_user(username="bob", password="pw12345")

    def _authed(self, request):
        force_authenticate(request, user=self.user)
        return request

    @mock.patch("apps.ai_gateway.client.httpx.Client")
    def test_wsgi_stream_is_incremental_with_a_synchronous_view(self, mock_client):
        upstream = mock_client.return_value.send.return_value
        upstream.status_code = 200
        upstream.headers = {"content-type": "text/event-stream"}
        emitted = []

        def chunks():
            emitted.append("first")
            yield b"data: first\n\n"
            emitted.append("second")
            yield b"data: second\n\n"

        upstream.iter_bytes.return_value = chunks()
        from apps.ai_gateway.views import ai_chat_relay

        request = self._authed(
            self.factory.post(
                "/api/ai/chat/",
                {"message": "hi"},
                format="json",
                HTTP_ACCEPT="text/event-stream",
            )
        )
        response = ai_chat_relay(request)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.is_async)
        self.assertEqual(response["Content-Type"], "text/event-stream")
        self.assertEqual(response["Cache-Control"], "no-store")
        self.assertEqual(response["X-Accel-Buffering"], "no")
        self.assertEqual(emitted, [])
        iterator = iter(response.streaming_content)
        self.assertEqual(next(iterator), b"data: first\n\n")
        self.assertEqual(emitted, ["first"])
        self.assertEqual(list(iterator), [b"data: second\n\n"])
        self.assertEqual(emitted, ["first", "second"])
        upstream.close.assert_called_once()
        mock_client.return_value.close.assert_called_once()

    @mock.patch("apps.ai_gateway.views.AIChatService")
    def test_options_and_unsupported_methods_use_standard_dispatch(self, service):
        from apps.ai_gateway.views import ai_chat_relay

        response = ai_chat_relay(self._authed(self.factory.options("/api/ai/chat/")))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(response["Allow"].split(", ")), {"POST", "OPTIONS"})
        response = ai_chat_relay(self._authed(self.factory.get("/api/ai/chat/")))
        self.assertEqual(response.status_code, 405)
        self.assertEqual(set(response["Allow"].split(", ")), {"POST", "OPTIONS"})
        self.assertEqual(service.mock_calls, [])

    @mock.patch("apps.ai_gateway.client.httpx.Client")
    @mock.patch("apps.ai_gateway.services.chat.logger")
    def test_midstream_failure_is_logged_and_closed(self, mock_logger, mock_client):
        """Once streaming starts the status is committed, so logging is the
        only diagnostic a mid-stream upstream failure gets. The stream must also
        end cleanly instead of raising at the client."""
        stream = mock_client.return_value.send.return_value
        stream.status_code = 200
        stream.headers = {"content-type": "text/event-stream"}
        stream.iter_bytes.side_effect = ConnectionError("reset")

        from apps.ai_gateway.views import ai_chat_relay

        request = self._authed(
            self.factory.post("/api/ai/chat/", {"message": "hi"}, format="json")
        )
        response = ai_chat_relay(request)
        # The generator logs and finishes rather than propagating the error.
        self.assertEqual(b"".join(response.streaming_content), b"")
        mock_logger.error.assert_called_once()
        args, kwargs = mock_logger.error.call_args
        self.assertEqual(args[0], "AI chat relay stream failed")
        self.assertEqual(kwargs["extra"]["error.type"], "ConnectionError")
        mock_client.return_value.close.assert_called()

    @mock.patch("apps.ai_gateway.client.httpx.Client")
    @mock.patch("apps.ai_gateway.services.chat.logger")
    def test_unreachable_upstream_returns_502_not_a_truncated_stream(
        self, mock_logger, mock_client
    ):
        """Connecting before committing to 200 avoids a stream that can never
        deliver anything: the client otherwise waits until it times out."""
        mock_client.return_value.send.side_effect = ConnectionError(
            "[Errno 111] Connection refused"
        )

        from apps.ai_gateway.views import ai_chat_relay

        request = self._authed(
            self.factory.post("/api/ai/chat/", {"message": "hi"}, format="json")
        )
        response = ai_chat_relay(request)
        self.assertEqual(response.status_code, 502)
        self.assertNotIn(b"Errno", response.content)
        self.assertNotIn(b"host.docker.internal", response.content)
        mock_logger.error.assert_called_once()
        mock_client.return_value.close.assert_called_once()

    @mock.patch("apps.ai_gateway.client.httpx.Client")
    @mock.patch("apps.ai_gateway.services.chat.logger")
    def test_upstream_error_status_is_not_relayed_as_success(
        self, mock_logger, mock_client
    ):
        """A 500 from the AI service must not be streamed as 200 text/event-stream."""
        upstream = mock_client.return_value.send.return_value
        upstream.raise_for_status.side_effect = RuntimeError(
            "500 Internal Server Error"
        )

        from apps.ai_gateway.views import ai_chat_relay

        request = self._authed(
            self.factory.post("/api/ai/chat/", {"message": "hi"}, format="json")
        )
        self.assertEqual(ai_chat_relay(request).status_code, 502)
