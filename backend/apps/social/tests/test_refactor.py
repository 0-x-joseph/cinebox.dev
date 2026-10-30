import uuid
from contextlib import redirect_stderr
from io import StringIO
from unittest.mock import Mock, patch

from django.core.cache import cache
from django.core.exceptions import PermissionDenied
from django.test import SimpleTestCase, TestCase
from django.urls import include, path, reverse
from rest_framework.test import APIClient, APITestCase

from apps.activity.choices import EventType
from apps.activity.models import Activity
from apps.notifications.models import Notification
from apps.social.models import Block, Follow
from apps.social.serializers import BlockedUsersQuerySerializer, FollowTargetSerializer
from apps.social.services.block import BlockService
from apps.social.services.follow import FollowService
from apps.social.views import follow as follow_views
from apps.users.models import User
from apps.users.services import UserService


class SocialInputSerializerTests(SimpleTestCase):
    def test_follow_target_is_a_validated_uuid(self):
        user_id = uuid.uuid4()
        serializer = FollowTargetSerializer(data={"user_id": str(user_id)})
        self.assertTrue(serializer.is_valid(), serializer.errors)
        self.assertEqual(serializer.validated_data["user_id"], user_id)
        serializer = FollowTargetSerializer(data={"user_id": "invalid"})
        self.assertFalse(serializer.is_valid())
        self.assertIn("user_id", serializer.errors)

    def test_block_list_defaults_and_positive_values(self):
        for data, expected in (
            ({}, {"page": 1, "page_size": 20}),
            ({"page": "2", "page_size": "1"}, {"page": 2, "page_size": 1}),
        ):
            with self.subTest(data=data):
                serializer = BlockedUsersQuerySerializer(data=data)
                self.assertTrue(serializer.is_valid(), serializer.errors)
                self.assertEqual(serializer.validated_data, expected)

    def test_block_list_rejects_invalid_pagination(self):
        for data in (
            {"page": "invalid"},
            {"page": "0"},
            {"page": "-1"},
            {"page_size": "invalid"},
            {"page_size": "0"},
            {"page_size": "-1"},
        ):
            with self.subTest(data=data):
                serializer = BlockedUsersQuerySerializer(data=data)
                self.assertFalse(serializer.is_valid())
                self.assertIn(next(iter(data)), serializer.errors)


class FollowServiceRefactorTests(TestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.follower = User.objects.create_user(username="follower")
        self.target = User.objects.create_user(username="target")

    def assertCounters(self, following, followers):
        self.follower.refresh_from_db()
        self.target.refresh_from_db()
        self.assertEqual(self.follower.following_count, following)
        self.assertEqual(self.target.followers_count, followers)

    def test_direct_mutations_invalidate_follow_and_profile_caches(self):
        self.assertEqual(FollowService.get_following_list(self.follower), [])
        self.assertEqual(FollowService.get_followers_list(self.target), [])
        self.assertEqual(UserService.get_profile("follower")["following_count"], 0)
        self.assertEqual(UserService.get_profile("target")["followers_count"], 0)

        with self.captureOnCommitCallbacks(execute=True):
            FollowService.follow_user(self.follower, self.target)
        self.assertEqual(len(FollowService.get_following_list(self.follower)), 1)
        self.assertEqual(len(FollowService.get_followers_list(self.target)), 1)
        self.assertEqual(UserService.get_profile("follower")["following_count"], 1)
        self.assertEqual(UserService.get_profile("target")["followers_count"], 1)

        with self.captureOnCommitCallbacks(execute=True):
            FollowService.unfollow_user(self.follower, self.target)
        self.assertEqual(FollowService.get_following_list(self.follower), [])
        self.assertEqual(FollowService.get_followers_list(self.target), [])
        self.assertEqual(UserService.get_profile("follower")["following_count"], 0)
        self.assertEqual(UserService.get_profile("target")["followers_count"], 0)

    def test_direct_follow_remains_idempotent(self):
        first, created = FollowService.follow_user(self.follower, self.target)
        self.assertTrue(created)
        second, created = FollowService.follow_user(self.follower, self.target)
        self.assertFalse(created)
        self.assertEqual(first.pk, second.pk)
        self.assertEqual(Notification.objects.count(), 1)
        self.assertCounters(1, 1)
        self.assertTrue(FollowService.unfollow_user(self.follower, self.target))
        self.assertFalse(FollowService.unfollow_user(self.follower, self.target))
        self.assertCounters(0, 0)

    def test_toggle_owns_activity_logging_and_preserves_notification_deduplication(
        self,
    ):
        for expected in ("followed", "unfollowed", "followed"):
            self.assertEqual(
                FollowService.toggle_follow(self.follower, self.target), expected
            )
        self.assertEqual(Notification.objects.count(), 1)
        self.assertCounters(1, 1)
        self.assertCountEqual(
            Activity.objects.filter(user=self.follower).values_list(
                "event_type", flat=True
            ),
            [
                EventType.FOLLOWED_USER,
                EventType.UNFOLLOWED_USER,
                EventType.FOLLOWED_USER,
            ],
        )
        for activity in Activity.objects.all():
            self.assertEqual(
                activity.properties, {"target_user_id": str(self.target.pk)}
            )

    def test_failed_activity_rolls_back_follow_and_notification(self):
        logger = Mock(side_effect=RuntimeError("activity unavailable"))
        with self.assertRaises(RuntimeError):
            FollowService.toggle_follow(
                self.follower, self.target, activity_logger=logger
            )
        logger.assert_called_once_with(
            EventType.FOLLOWED_USER, {"target_user_id": str(self.target.pk)}
        )
        self.assertFalse(Follow.objects.exists())
        self.assertFalse(Notification.objects.exists())
        self.assertFalse(Activity.objects.exists())
        self.assertCounters(0, 0)

    def test_failed_activity_rolls_back_unfollow_and_counters(self):
        FollowService.follow_user(self.follower, self.target)
        with self.assertRaises(RuntimeError):
            FollowService.toggle_follow(
                self.follower,
                self.target,
                activity_logger=Mock(side_effect=RuntimeError("activity unavailable")),
            )
        self.assertTrue(FollowService.is_following(self.follower, self.target))
        self.assertEqual(Notification.objects.count(), 1)
        self.assertFalse(Activity.objects.exists())
        self.assertCounters(1, 1)

    def test_block_removes_mutual_follows_and_invalidates_both_parties_caches(self):
        FollowService.follow_user(self.follower, self.target)
        FollowService.follow_user(self.target, self.follower)
        for user in (self.follower, self.target):
            self.assertEqual(len(FollowService.get_following_list(user)), 1)
            self.assertEqual(len(FollowService.get_followers_list(user)), 1)
            UserService.get_profile(user.username)
        with self.captureOnCommitCallbacks(execute=True):
            BlockService.block(self.follower, self.target)
        for user in (self.follower, self.target):
            self.assertEqual(FollowService.get_following_list(user), [])
            self.assertEqual(FollowService.get_followers_list(user), [])
            profile = UserService.get_profile(user.username)
            self.assertEqual(profile["followers_count"], 0)
            self.assertEqual(profile["following_count"], 0)

    def test_follow_authorization_ignores_a_stale_negative_block_cache(self):
        self.assertFalse(BlockService.is_blocked(self.follower, self.target))
        for blocker, blocked in (
            (self.follower, self.target),
            (self.target, self.follower),
        ):
            with self.subTest(blocker=blocker.username):
                block = Block.objects.create(blocker=blocker, blocked=blocked)
                with self.assertRaises(PermissionDenied):
                    FollowService.follow_user(self.follower, self.target)
                block.delete()
        self.assertFalse(Follow.objects.exists())
        self.assertFalse(Notification.objects.exists())

    def test_toggle_can_remove_a_legacy_follow_even_when_the_pair_is_blocked(self):
        Follow.objects.create(follower=self.follower, following=self.target)
        Block.objects.create(blocker=self.target, blocked=self.follower)
        self.assertEqual(
            FollowService.toggle_follow(self.follower, self.target), "unfollowed"
        )
        self.assertFalse(Follow.objects.exists())
        self.assertCounters(0, 0)


class SocialRefactorAPITests(APITestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.user = User.objects.create_user(username="reader")
        self.target = User.objects.create_user(username="target")
        self.client.force_authenticate(self.user)

    def test_follow_request_metadata_is_preserved(self):
        session = self.client.session
        session["marker"] = "request-context"
        session.save()
        url = reverse("toggle-follow", args=[self.target.pk])
        response = self.client.post(
            url,
            HTTP_USER_AGENT="social-tests",
            HTTP_REFERER="https://example.test/",
            REMOTE_ADDR="198.51.100.23",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, {"status": "followed"})
        activity = Activity.objects.get(
            user=self.user, event_type=EventType.FOLLOWED_USER
        )
        self.assertEqual(activity.properties, {"target_user_id": str(self.target.pk)})
        self.assertEqual(activity.session, session.session_key)
        self.assertEqual(
            activity.context,
            {
                "ip": "198.51.100.23",
                "user_agent": "social-tests",
                "referrer": "https://example.test/",
                "path": url,
            },
        )

    def test_invalid_follow_uuid_is_rejected_before_the_service(self):
        with patch.object(FollowService, "toggle_follow") as toggle:
            response = self.client.post(reverse("toggle-follow", args=["invalid"]))
        self.assertEqual(response.status_code, 400)
        self.assertIn("user_id", response.data)
        toggle.assert_not_called()
        self.assertFalse(Activity.objects.exists())

    def test_unknown_follow_target_keeps_the_existing_404_payload(self):
        response = self.client.post(reverse("toggle-follow", args=[uuid.uuid4()]))
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.data, {"error": "UserId does not exist"})

    def test_follow_list_pagination_and_rendered_envelope_are_preserved(self):
        for index in range(21):
            peer = User.objects.create_user(username=f"peer-{index}")
            Follow.objects.create(follower=self.user, following=peer)
            Follow.objects.create(follower=peer, following=self.user)
        for route in ("following-list", "follower-list"):
            with self.subTest(route=route):
                url = reverse(route, args=[self.user.username])
                first = self.client.get(url, {"page_size": 1})
                self.assertEqual(first.status_code, 200)
                self.assertEqual(first.data["count"], 21)
                self.assertEqual(len(first.data["results"]), 20)
                last = self.client.get(url, {"page": "last"})
                self.assertEqual(last.status_code, 200)
                self.assertEqual(len(last.data["results"]), 1)
                self.assertIsNone(last.data["next"])
                rendered = first.json()
                self.assertEqual(rendered["data"], first.data["results"])
                self.assertEqual(rendered["meta"]["pagination"]["count"], 21)
                for page in ("invalid", "0", "999"):
                    with self.subTest(page=page):
                        self.assertEqual(
                            self.client.get(url, {"page": page}).status_code, 404
                        )

    def test_block_query_validation_happens_before_the_service(self):
        for query in ({"page": "bad"}, {"page": "0"}, {"page_size": "-1"}):
            with self.subTest(query=query):
                with patch.object(BlockService, "blocked_ids_paginated") as listing:
                    response = self.client.get(reverse("list-blocked"), query)
                self.assertEqual(response.status_code, 400)
                self.assertIn(next(iter(query)), response.data)
                listing.assert_not_called()

    def test_block_pages_still_return_plain_lists_and_the_authors_private_note(self):
        another = User.objects.create_user(username="another")
        first = BlockService.block(self.user, self.target, reason="My private note")
        BlockService.block(self.user, another)
        response = self.client.get(
            reverse("list-blocked"), {"page": "2", "page_size": "1"}
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.data,
            [
                {
                    "user_id": str(self.target.pk),
                    "username": self.target.username,
                    "reason": "My private note",
                    "created_at": first.created_at.isoformat(),
                }
            ],
        )

    def test_blockers_still_return_all_rows_without_private_notes(self):
        another = User.objects.create_user(username="another")
        for user in (self.target, another):
            BlockService.block(user, self.user, reason="Someone else's private note")
        response = self.client.get(
            reverse("list-blockers"), {"page": "invalid", "page_size": "0"}
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 2)
        for row in response.data:
            self.assertEqual(set(row), {"user_id", "username", "created_at"})
        self.assertNotIn("private note", response.content.decode())

    def test_failed_request_activity_is_a_safe_500_and_rolls_back_the_follow(self):
        with (
            patch.object(
                follow_views,
                "log_with_req",
                side_effect=RuntimeError("internal-storage-detail"),
            ),
            patch("core.exceptions.logger") as logger,
        ):
            response = self.client.post(reverse("toggle-follow", args=[self.target.pk]))
        self.assertEqual(response.status_code, 500)
        self.assertIn("detail", response.data)
        self.assertNotIn("internal-storage-detail", response.content.decode())
        logger.exception.assert_called_once()
        self.assertFalse(Follow.objects.exists())
        self.assertFalse(Notification.objects.exists())
        self.assertFalse(Activity.objects.exists())

    def test_unexpected_read_failure_uses_the_central_error_handler(self):
        with (
            patch.object(
                FollowService,
                "get_following_list",
                side_effect=RuntimeError("database-detail"),
            ),
            patch("core.exceptions.logger") as logger,
        ):
            response = self.client.get(
                reverse("following-list", args=[self.user.username])
            )
        self.assertEqual(response.status_code, 500)
        self.assertNotIn("database-detail", response.content.decode())
        logger.exception.assert_called_once()

    def test_all_social_routes_still_require_authentication(self):
        client = APIClient()
        routes = (
            ("post", "toggle-follow", [self.target.pk]),
            ("get", "following-list", [self.user.username]),
            ("get", "follower-list", [self.user.username]),
            ("get", "follwers-count", [self.user.username]),
            ("get", "following-count", [self.user.username]),
            ("post", "block-user", []),
            ("delete", "unblock-user", [self.target.pk]),
            ("get", "list-blocked", []),
            ("get", "list-blockers", []),
            ("get", "block-status", [self.target.pk]),
        )
        for method, route, args in routes:
            with self.subTest(route=route):
                response = getattr(client, method)(reverse(route, args=args))
                self.assertEqual(response.status_code, 401)


class SocialSchemaTests(SimpleTestCase):
    def test_schemas_match_follow_pagination_and_block_list_contracts(self):
        from drf_spectacular.generators import SchemaGenerator

        diagnostics = StringIO()
        with redirect_stderr(diagnostics):
            schema = SchemaGenerator(
                patterns=[path("api/v1/social/", include("apps.social.urls"))]
            ).get_schema(request=None, public=True)
        self.assertEqual(diagnostics.getvalue(), "")
        self.assertEqual(len(schema["paths"]), 10)
        for route, methods in schema["paths"].items():
            for method, operation in methods.items():
                with self.subTest(route=route, method=method):
                    self.assertTrue(operation["summary"])
                    self.assertIn(
                        operation["tags"][0], ("Social - Follow", "Social - Blocks")
                    )
        fields = schema["components"]["schemas"]["FollowPage"]["properties"]
        self.assertEqual(set(fields), {"count", "next", "previous", "results"})
        listing = schema["paths"]["/api/v1/social/blocks/list/"]["get"]
        params = {item["name"]: item for item in listing["parameters"]}
        self.assertEqual(set(params), {"page", "page_size"})
        self.assertEqual(params["page"]["schema"]["minimum"], 1)
        blockers = schema["paths"]["/api/v1/social/blocks/blockers/"]["get"]
        self.assertFalse(blockers.get("parameters", []))
