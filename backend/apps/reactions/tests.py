import threading
from contextlib import redirect_stderr
from io import StringIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db import connections
from django.test import SimpleTestCase, TestCase, TransactionTestCase
from django.test.testcases import skipUnlessDBFeature
from django.urls import include, path, reverse
from rest_framework.test import APIClient, APITestCase
from rest_framework_simplejwt.tokens import AccessToken

from apps.activity.choices import EventType
from apps.activity.models import Activity
from apps.activity.services import log as activity_log
from apps.ai_gateway.models import Interaction
from apps.media.models import Media
from apps.notifications.models import Notification
from apps.posts.models import Post
from apps.posts.services import PostService
from apps.reactions.models import PostVote, Reaction
from apps.reactions.serializers import (
    BulkMediaReactionInputSerializer,
    ReactionInputSerializer,
    VoteInputSerializer,
)
from apps.reactions.services import PostVoteService, ReactionService

User = get_user_model()


class ReactionInputSerializerTests(SimpleTestCase):
    def test_bulk_ids_are_coerced_and_deduplicated_in_first_occurrence_order(self):
        serializer = BulkMediaReactionInputSerializer(
            data={"media_ids": ["550_movie", 42, "550_movie", "42", "7_tv"]}
        )
        self.assertTrue(serializer.is_valid(), serializer.errors)
        self.assertEqual(
            serializer.validated_data["media_ids"], ["550_movie", "42", "7_tv"]
        )

    def test_bulk_ids_preserve_literal_string_values(self):
        serializer = BulkMediaReactionInputSerializer(
            data={"media_ids": [" 550_movie ", "550_movie"]}
        )
        self.assertTrue(serializer.is_valid(), serializer.errors)
        self.assertEqual(
            serializer.validated_data["media_ids"], [" 550_movie ", "550_movie"]
        )

    def test_bulk_request_rejects_missing_empty_non_list_and_oversized_ids(self):
        for payload in (
            {},
            {"media_ids": []},
            {"media_ids": "550_movie"},
            {"media_ids": None},
            {"media_ids": ["550_movie"] * 201},
        ):
            with self.subTest(payload=payload):
                serializer = BulkMediaReactionInputSerializer(data=payload)
                self.assertFalse(serializer.is_valid())
                self.assertIn("media_ids", serializer.errors)

    def test_bulk_request_rejects_non_scalar_ids(self):
        for value in (None, True, False, {}, [], ""):
            with self.subTest(value=value):
                serializer = BulkMediaReactionInputSerializer(
                    data={"media_ids": [value]}
                )
                self.assertFalse(serializer.is_valid())
                self.assertIn("media_ids", serializer.errors)

    def test_bulk_request_accepts_200_ids_before_deduplication(self):
        serializer = BulkMediaReactionInputSerializer(data={"media_ids": ["x"] * 200})
        self.assertTrue(serializer.is_valid(), serializer.errors)
        self.assertEqual(serializer.validated_data, {"media_ids": ["x"]})

    def test_reaction_and_vote_choices_are_validated_by_serializers(self):
        for serializer_class, field, valid, invalid in (
            (ReactionInputSerializer, "kind", ("like", "dislike"), ("love", "", None)),
            (VoteInputSerializer, "value", (1, -1, "1", "-1"), (0, 5, True, None)),
        ):
            for value in valid:
                with self.subTest(serializer=serializer_class, value=value):
                    serializer = serializer_class(data={field: value})
                    self.assertTrue(serializer.is_valid(), serializer.errors)
            for value in invalid:
                with self.subTest(serializer=serializer_class, value=value):
                    self.assertFalse(serializer_class(data={field: value}).is_valid())


class ReactionFixtureMixin:
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(username="reader")
        cls.author = User.objects.create_user(username="author")
        cls.media = Media.objects.create(
            tmdb_id=550, media_type="movie", title="Fight Club"
        )
        cls.other_media = Media.objects.create(
            tmdb_id=1399, media_type="tv", title="Game of Thrones"
        )
        cls.post = Post.objects.create(
            author=cls.author, media=cls.media, title="A discussion", path="00000001"
        )

    def setUp(self):
        super().setUp()
        cache.clear()
        self.addCleanup(cache.clear)


class ReactionServiceTests(ReactionFixtureMixin, TestCase):
    def test_media_toggle_creates_switches_and_removes_with_matching_activity(self):
        for kind, created, counts, current, event, properties in (
            (
                "like",
                True,
                {"like": 1, "dislike": 0},
                "like",
                EventType.LIKE,
                {"media_id": self.media.pk, "created": True, "changed": False},
            ),
            (
                "dislike",
                False,
                {"like": 0, "dislike": 1},
                "dislike",
                EventType.DISLIKE,
                {"media_id": self.media.pk, "created": False, "changed": True},
            ),
            (
                "dislike",
                False,
                {"like": 0, "dislike": 0},
                None,
                EventType.REACTION_REMOVED,
                {"media_id": self.media.pk, "removed": True},
            ),
        ):
            with self.subTest(kind=kind, current=current):
                state, was_created = ReactionService.toggle(self.user, self.media, kind)
                self.assertEqual(was_created, created)
                self.assertEqual(
                    state,
                    {
                        "media_id": self.media.pk,
                        "counts": counts,
                        "user_reaction": current,
                    },
                )
                activity = Activity.objects.latest("pk")
                self.assertEqual(activity.user_id, self.user.pk)
                self.assertEqual(activity.event_type, event)
                self.assertEqual(activity.properties, properties)
        self.assertFalse(Reaction.objects.exists())
        self.assertCountEqual(
            Interaction.objects.values_list("action", flat=True), ["like", "dislike"]
        )
        self.assertFalse(Notification.objects.exists())

    def test_media_counts_include_other_users_without_leaking_their_reaction(self):
        Reaction.objects.create(user=self.author, media=self.media, kind="dislike")
        self.assertEqual(
            ReactionService.get_state(self.user, self.media),
            {
                "media_id": self.media.pk,
                "counts": {"like": 0, "dislike": 1},
                "user_reaction": None,
            },
        )
        state, _ = ReactionService.toggle(self.user, self.media, "like")
        self.assertEqual(state["counts"], {"like": 1, "dislike": 1})
        self.assertEqual(state["user_reaction"], "like")

    def test_bulk_state_uses_two_queries_even_for_200_ids(self):
        Reaction.objects.create(user=self.user, media=self.media, kind="like")
        Reaction.objects.create(user=self.author, media=self.media, kind="dislike")
        ids = [self.media.pk, self.other_media.pk] + [
            f"missing-{i}" for i in range(198)
        ]
        with self.assertNumQueries(2):
            states = ReactionService.get_bulk_states(self.user, ids)
        self.assertEqual([state["media_id"] for state in states], ids)
        self.assertEqual(
            states[0],
            {
                "media_id": self.media.pk,
                "like_count": 1,
                "dislike_count": 1,
                "user_reaction": "like",
            },
        )
        for state in states[1:]:
            self.assertEqual(
                (state["like_count"], state["dislike_count"], state["user_reaction"]),
                (0, 0, None),
            )
        self.assertFalse(Activity.objects.exists())

    def test_failed_activity_rolls_back_media_reaction_activity_and_ai_outbox(self):
        def fail_after_logging(*args, **kwargs):
            activity_log(*args, **kwargs)
            raise RuntimeError("activity failure")

        with patch("apps.reactions.services.log", side_effect=fail_after_logging):
            with self.assertRaises(RuntimeError):
                ReactionService.toggle(self.user, self.media, "like")
        self.assertFalse(Reaction.objects.exists())
        self.assertFalse(Activity.objects.exists())
        self.assertFalse(Interaction.objects.exists())

    def test_failed_activity_rolls_back_media_switch_and_removal(self):
        reaction = Reaction.objects.create(
            user=self.user, media=self.media, kind="like"
        )
        for kind in ("dislike", "like"):
            with self.subTest(kind=kind):
                with patch("apps.reactions.services.log", side_effect=RuntimeError):
                    with self.assertRaises(RuntimeError):
                        ReactionService.toggle(self.user, self.media, kind)
                reaction.refresh_from_db()
                self.assertEqual(reaction.kind, "like")
        self.assertFalse(Activity.objects.exists())

    def test_post_vote_transitions_invalidate_vote_and_post_detail_caches(self):
        for expected, operation in (
            (1, lambda: PostVoteService.upvote(self.user, self.post)),
            (-1, lambda: PostVoteService.downvote(self.user, self.post)),
            (0, lambda: PostVoteService.remove_vote(self.user, self.post)),
        ):
            with self.subTest(expected=expected):
                PostVoteService.get_counts(self.post)
                PostVoteService.get_score(self.post)
                PostService.detail(self.post, self.user)
                operation()
                self.assertEqual(
                    PostVoteService.get_state(self.user, self.post)["score"], expected
                )
                self.assertEqual(PostVoteService.get_score(self.post), expected)
                self.assertEqual(
                    PostService.detail(self.post, self.user)["score"], expected
                )

    def test_vote_notifications_remain_deduplicated_across_toggle_cycles(self):
        for operation in (
            PostVoteService.upvote,
            PostVoteService.upvote,
            PostVoteService.downvote,
            PostVoteService.upvote,
            PostVoteService.downvote,
            PostVoteService.downvote,
        ):
            operation(self.user, self.post)
        self.assertCountEqual(
            Notification.objects.values_list("event_type", flat=True),
            [Notification.Type.UPVOTE, Notification.Type.DOWNVOTE],
        )
        for notification in Notification.objects.all():
            self.assertEqual(notification.recipient_id, self.author.pk)
            self.assertEqual(notification.actor_id, self.user.pk)
            self.assertEqual(notification.object_id, str(self.post.pk))
        self.assertEqual(Activity.objects.count(), 6)

    def test_failed_vote_activity_rolls_back_creation_and_notification(self):
        for operation in (PostVoteService.upvote, PostVoteService.downvote):
            with self.subTest(operation=operation.__name__):
                with patch("apps.reactions.services.log", side_effect=RuntimeError):
                    with self.assertRaises(RuntimeError):
                        operation(self.user, self.post)
        self.assertFalse(PostVote.objects.exists())
        self.assertFalse(Notification.objects.exists())
        self.assertFalse(Activity.objects.exists())

    def test_failed_vote_activity_rolls_back_switch_and_new_notification(self):
        for value in (PostVote.UPVOTE, PostVote.DOWNVOTE):
            with self.subTest(value=value):
                PostVote.objects.all().delete()
                Notification.objects.all().delete()
                PostVote.objects.create(user=self.user, post=self.post, value=value)
                existing_alerts = list(Notification.objects.values())
                with patch("apps.reactions.services.log", side_effect=RuntimeError):
                    with self.assertRaises(RuntimeError):
                        PostVoteService.set_vote(self.user, self.post, -value)
                self.assertEqual(PostVote.objects.get().value, value)
                self.assertEqual(list(Notification.objects.values()), existing_alerts)

    def test_failed_vote_activity_rolls_back_toggle_and_explicit_removal(self):
        PostVote.objects.create(user=self.user, post=self.post, value=1)
        for operation in (PostVoteService.upvote, PostVoteService.remove_vote):
            with self.subTest(operation=operation.__name__):
                with patch("apps.reactions.services.log", side_effect=RuntimeError):
                    with self.assertRaises(RuntimeError):
                        operation(self.user, self.post)
                self.assertEqual(PostVote.objects.get().value, 1)
                self.assertEqual(Notification.objects.count(), 1)


class ReactionAPITests(ReactionFixtureMixin, APITestCase):
    def setUp(self):
        super().setUp()
        self.client.force_authenticate(self.user)

    def test_media_toggle_success_shape_status_and_json_envelope_are_preserved(self):
        url = reverse("reactions:react", args=[self.media.pk])
        for kind, status, counts, current in (
            ("like", 201, {"like": 1, "dislike": 0}, "like"),
            ("dislike", 200, {"like": 0, "dislike": 1}, "dislike"),
            ("dislike", 200, {"like": 0, "dislike": 0}, None),
        ):
            with self.subTest(kind=kind, current=current):
                response = self.client.post(url, {"kind": kind}, format="json")
                self.assertEqual(response.status_code, status)
                self.assertEqual(
                    response.data,
                    {
                        "media_id": self.media.pk,
                        "counts": counts,
                        "user_reaction": current,
                    },
                )
                self.assertEqual(response.json()["data"], response.data)
                self.assertTrue(response.json()["success"])

    def test_legacy_media_delete_still_creates_switches_and_toggles(self):
        url = reverse("reactions:react", args=[self.media.pk])
        for kind, status, current in (
            ("like", 201, "like"),
            ("dislike", 200, "dislike"),
            ("dislike", 200, None),
        ):
            with self.subTest(kind=kind, current=current):
                response = self.client.delete(url, {"kind": kind}, format="json")
                self.assertEqual(response.status_code, status)
                self.assertEqual(response.data["user_reaction"], current)

    def test_invalid_reaction_kind_never_reaches_the_service(self):
        url = reverse("reactions:react", args=[self.media.pk])
        for method in ("post", "delete"):
            for payload in ({}, {"kind": "love"}, {"kind": None}):
                with self.subTest(method=method, payload=payload):
                    with patch.object(ReactionService, "toggle") as toggle:
                        response = getattr(self.client, method)(
                            url, payload, format="json"
                        )
                    self.assertEqual(response.status_code, 400)
                    self.assertIn("kind", response.data)
                    toggle.assert_not_called()

    def test_bulk_response_preserves_shape_zero_counts_and_scoped_user_state(self):
        Reaction.objects.create(user=self.author, media=self.media, kind="like")
        Reaction.objects.create(user=self.user, media=self.other_media, kind="dislike")
        response = self.client.post(
            reverse("reactions:bulk"),
            {
                "media_ids": [
                    self.other_media.pk,
                    self.media.pk,
                    self.other_media.pk,
                    42,
                ],
            },
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.data,
            {
                "results": [
                    {
                        "media_id": self.other_media.pk,
                        "like_count": 0,
                        "dislike_count": 1,
                        "user_reaction": "dislike",
                    },
                    {
                        "media_id": self.media.pk,
                        "like_count": 1,
                        "dislike_count": 0,
                        "user_reaction": None,
                    },
                    {
                        "media_id": "42",
                        "like_count": 0,
                        "dislike_count": 0,
                        "user_reaction": None,
                    },
                ]
            },
        )
        self.assertEqual(response.json()["data"], response.data)

    def test_invalid_bulk_input_is_rejected_before_service_queries(self):
        for payload in (
            [],
            {},
            {"media_ids": [True]},
            {"media_ids": [None]},
            {"media_ids": [{}]},
            {"media_ids": ["x"] * 201},
        ):
            with self.subTest(payload=payload):
                with patch.object(ReactionService, "get_bulk_states") as states:
                    response = self.client.post(
                        reverse("reactions:bulk"), payload, format="json"
                    )
                self.assertEqual(response.status_code, 400)
                states.assert_not_called()

    def test_media_state_read_does_not_record_activity(self):
        response = self.client.get(reverse("reactions:state", args=[self.media.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.data,
            {
                "media_id": self.media.pk,
                "counts": {"like": 0, "dislike": 0},
                "user_reaction": None,
            },
        )
        self.assertFalse(Activity.objects.exists())

    def test_post_vote_success_shape_and_toggle_status_codes_are_preserved(self):
        url = reverse("reactions:post-set-vote", args=[self.post.pk])
        for value, status, up, down, current in (
            ("1", 201, 1, 0, 1),
            (-1, 200, 0, 1, -1),
            (-1, 200, 0, 0, None),
        ):
            with self.subTest(value=value, current=current):
                response = self.client.post(url, {"value": value}, format="json")
                self.assertEqual(response.status_code, status)
                self.assertEqual(
                    response.data,
                    {
                        "post_id": self.post.pk,
                        "upvotes": up,
                        "downvotes": down,
                        "score": up - down,
                        "user_vote": current,
                    },
                )

    def test_explicit_vote_removal_is_idempotent_and_scoped_to_the_caller(self):
        PostVote.objects.create(user=self.author, post=self.post, value=-1)
        PostVoteService.upvote(self.user, self.post)
        url = reverse("reactions:post-vote-remove", args=[self.post.pk])
        for _ in range(2):
            response = self.client.delete(url)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.data["downvotes"], 1)
            self.assertEqual(response.data["score"], -1)
            self.assertIsNone(response.data["user_vote"])
        self.assertEqual(PostVote.objects.get().user_id, self.author.pk)

    def test_invalid_vote_input_never_reaches_the_service(self):
        url = reverse("reactions:post-set-vote", args=[self.post.pk])
        for payload in ({}, {"value": 0}, {"value": True}, {"value": "bad"}):
            with self.subTest(payload=payload):
                with patch.object(PostVoteService, "set_vote") as set_vote:
                    response = self.client.post(url, payload, format="json")
                self.assertEqual(response.status_code, 400)
                self.assertIn("value", response.data)
                set_vote.assert_not_called()

    def test_anonymous_post_vote_state_remains_public_without_a_user_vote(self):
        PostVoteService.upvote(self.user, self.post)
        response = APIClient().get(
            reverse("reactions:post-vote-state", args=[self.post.pk])
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["score"], 1)
        self.assertIsNone(response.data["user_vote"])

    def test_other_reaction_operations_still_require_authentication(self):
        for method, route, args in (
            ("post", "react", [self.media.pk]),
            ("delete", "react", [self.media.pk]),
            ("get", "state", [self.media.pk]),
            ("post", "bulk", []),
            ("post", "post-upvote", [self.post.pk]),
            ("post", "post-downvote", [self.post.pk]),
            ("post", "post-set-vote", [self.post.pk]),
            ("delete", "post-vote-remove", [self.post.pk]),
        ):
            with self.subTest(method=method, route=route):
                response = getattr(APIClient(), method)(
                    reverse(f"reactions:{route}", args=args)
                )
                self.assertEqual(response.status_code, 401)

    def test_cookie_authenticated_writes_still_require_csrf(self):
        browser = APIClient(enforce_csrf_checks=True)
        browser.cookies["access-token"] = str(AccessToken.for_user(self.user))
        url = reverse("reactions:react", args=[self.media.pk])
        response = browser.post(url, {"kind": "like"}, format="json")
        self.assertEqual(response.status_code, 403)
        self.assertFalse(Reaction.objects.exists())
        response = browser.post(
            url,
            {"kind": "like"},
            format="json",
            HTTP_X_CSRFTOKEN=browser.cookies["csrftoken"].value,
        )
        self.assertEqual(response.status_code, 201)

    def test_missing_media_and_post_still_return_404(self):
        for method, route, args in (
            ("post", "react", ["missing"]),
            ("get", "state", ["missing"]),
            ("post", "post-upvote", [99999]),
            ("get", "post-vote-state", [99999]),
        ):
            with self.subTest(route=route):
                response = getattr(self.client, method)(
                    reverse(f"reactions:{route}", args=args)
                )
                self.assertEqual(response.status_code, 404)

    def test_unexpected_failure_is_safe_and_rolls_back_the_media_reaction(self):
        with (
            patch(
                "apps.reactions.services.log",
                side_effect=RuntimeError("internal-detail"),
            ),
            patch("core.exceptions.logger") as logger,
        ):
            response = self.client.post(
                reverse("reactions:react", args=[self.media.pk]),
                {"kind": "like"},
                format="json",
            )
        self.assertEqual(response.status_code, 500)
        self.assertNotIn("internal-detail", response.content.decode())
        logger.exception.assert_called_once()
        self.assertFalse(Reaction.objects.exists())


class ReactionSchemaTests(SimpleTestCase):
    def test_all_operations_have_named_contracts_and_actual_creation_statuses(self):
        from drf_spectacular.generators import SchemaGenerator

        diagnostics = StringIO()
        with redirect_stderr(diagnostics):
            schema = SchemaGenerator(
                patterns=[path("api/v1/reactions/", include("apps.reactions.urls"))]
            ).get_schema(request=None, public=True)
        self.assertEqual(diagnostics.getvalue(), "")
        self.assertEqual(len(schema["paths"]), 8)
        operations = [
            operation
            for methods in schema["paths"].values()
            for operation in methods.values()
        ]
        self.assertEqual(len(operations), 9)
        for operation in operations:
            self.assertTrue(operation["summary"])
            self.assertIn(
                operation["tags"][0], ("Reactions - Media", "Reactions - Post Votes")
            )
        for suffix in ("upvote/", "downvote/", "vote/"):
            operation = schema["paths"][
                f"/api/v1/reactions/posts/{{post_id}}/{suffix}"
            ]["post"]
            self.assertIn("201", operation["responses"])
        toggle = schema["paths"]["/api/v1/reactions/media/{media_id}/"]
        self.assertIn("201", toggle["delete"]["responses"])
        self.assertTrue(toggle["post"]["requestBody"]["required"])
        self.assertEqual(
            toggle["post"]["requestBody"]["content"]["application/json"]["schema"],
            {"$ref": "#/components/schemas/ReactionInput"},
        )
        # Spectacular omits DELETE bodies; API tests cover its required kind.
        self.assertNotIn("requestBody", toggle["delete"])
        self.assertIn("DELETE both require a kind", toggle["delete"]["description"])
        ids = schema["components"]["schemas"]["BulkMediaReactionInput"]["properties"][
            "media_ids"
        ]
        self.assertEqual((ids["minItems"], ids["maxItems"]), (1, 200))
        self.assertEqual(ids["items"]["type"], "string")


class ReactionConcurrencyTests(TransactionTestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.user = User.objects.create_user(username="voter")
        self.author = User.objects.create_user(username="author")
        self.media = Media.objects.create(
            tmdb_id=550, media_type="movie", title="Movie"
        )
        self.post = Post.objects.create(
            author=self.author, media=self.media, title="Post", path="00000001"
        )

    def _run_concurrently(self, operation):
        barrier = threading.Barrier(2)
        results, errors = [], []

        def worker():
            try:
                barrier.wait(timeout=10)
                results.append(operation())
            except Exception as exc:
                errors.append(exc)
            finally:
                connections.close_all()

        threads = [threading.Thread(target=worker) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=30)
        self.assertFalse(any(thread.is_alive() for thread in threads))
        self.assertEqual(errors, [])
        return results

    @skipUnlessDBFeature("has_select_for_update")
    def test_concurrent_first_media_toggles_create_then_remove(self):
        results = self._run_concurrently(
            lambda: ReactionService.toggle(self.user, self.media, "like")
        )
        self.assertCountEqual([created for _, created in results], [True, False])
        self.assertFalse(Reaction.objects.exists())
        self.assertEqual(Activity.objects.count(), 2)
        self.assertEqual(Interaction.objects.count(), 1)

    @skipUnlessDBFeature("has_select_for_update")
    def test_concurrent_first_post_toggles_create_then_remove(self):
        results = self._run_concurrently(
            lambda: PostVoteService.upvote(self.user, self.post)
        )
        self.assertCountEqual([action for _, action in results], ["created", "removed"])
        self.assertFalse(PostVote.objects.exists())
        self.assertEqual(Activity.objects.count(), 2)
        self.assertEqual(Notification.objects.count(), 1)
