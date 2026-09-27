from datetime import date
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings

from apps.activity.choices import EventType
from apps.activity.models import Activity
from apps.ai_gateway.mappers import activity_to_interaction
from apps.ai_gateway.models import Interaction
from apps.ai_gateway.serializers import InteractionSerializer
from apps.ai_gateway.tasks import deliver_user_batch, drain_outbox
from apps.ai_gateway.views import ai_proxy_view
from apps.media.models import Media
from rest_framework.test import APIRequestFactory, force_authenticate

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
        activity.properties = {"tmdb_id": self.media.tmdb_id, "media_type": "movie", "extra": 1}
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

    @mock.patch("apps.ai_gateway.tasks.bulk_forward_interactions")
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

    @mock.patch("apps.ai_gateway.tasks.bulk_forward_interactions")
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
        a1 = self._interaction(self.user_a)
        a2 = self._interaction(self.user_a, tmdb_id=603)
        b1 = self._interaction(self.user_b, tmdb_id=603)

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
        self.factory = APIRequestFactory()
        self.user = User.objects.create_user(username="alice", password="pw12345")

    def test_analytics_endpoint_requires_authentication(self):
        request = self.factory.get("/api/ai/analytics/users/me/")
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

