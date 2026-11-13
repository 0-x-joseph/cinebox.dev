from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Event
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db import close_old_connections, transaction
from django.test import TestCase, TransactionTestCase
from django.urls import reverse
from django.utils import timezone
from drf_spectacular.generators import SchemaGenerator
from rest_framework import status
from rest_framework.test import APIClient, APITestCase
from rest_framework_simplejwt.tokens import AccessToken

from apps.activity.choices import EventType
from apps.activity.models import Activity
from apps.media.models import Media
from apps.notifications.models import Notification
from apps.posts.exceptions import (
    DepthLimitExceeded,
    InvalidPostDataError,
    NotPostAuthorError,
)
from apps.posts.managers import PostQuerySet
from apps.posts.models import Post
from apps.posts.services import CACHE_PREFIX, PostService, hot_score
from apps.reactions.exceptions import InvalidVoteError
from apps.reactions.models import PostVote
from apps.reactions.services import PostVoteService
from apps.social.models import Block
from core.cache import cached, namespace_key

User = get_user_model()


def make_media(tmdb_id=101, media_type="movie", title="Inception"):
    return Media.objects.create(tmdb_id=tmdb_id, media_type=media_type, title=title)


class PostModelTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user(
            username="testuser", password="testpassword123"
        )
        self.media = make_media()

    def test_create_top_level_sets_tree_metadata(self):
        post = PostService.create_post(self.user, self.media, title="Hello")
        self.assertEqual(post.depth, 0)
        self.assertIsNone(post.parent)
        self.assertEqual(post.root_id, post.id)
        self.assertEqual(post.path, f"{post.id:08d}")
        self.assertTrue(Post.objects.filter(pk=post.pk).exists())

    def test_reply_nests_under_parent(self):
        top = PostService.create_post(self.user, self.media, title="Top")
        reply = PostService.reply(self.user, top, body="Nice movie")
        self.assertEqual(reply.parent_id, top.id)
        self.assertEqual(reply.root_id, top.id)
        self.assertEqual(reply.depth, 1)
        self.assertEqual(reply.path, f"{top.path}/{reply.id:08d}")
        self.assertEqual(reply.media_id, top.media_id)

    def test_nested_reply_uses_top_root(self):
        top = PostService.create_post(self.user, self.media, title="Top")
        r1 = PostService.reply(self.user, top, body="r1")
        r2 = PostService.reply(self.user, r1, body="r2")
        self.assertEqual(r2.root_id, top.id)
        self.assertEqual(r2.depth, 2)

    def test_top_level_requires_title(self):
        with self.assertRaises(InvalidPostDataError):
            PostService.create_post(self.user, self.media, title="  ", body="x")

    def test_reply_requires_body(self):
        top = PostService.create_post(self.user, self.media, title="Top")
        with self.assertRaises(InvalidPostDataError):
            PostService.reply(self.user, top, body="   ")


class PostVoteServiceTests(TestCase):
    def setUp(self):
        cache.clear()
        self.alice = User.objects.create_user(
            username="alice", password="testpassword123"
        )
        self.bob = User.objects.create_user(username="bob", password="testpassword123")
        self.media = make_media()
        self.post = PostService.create_post(self.alice, self.media, title="Post")

    def test_upvote_creates_and_counts(self):
        vote, action = PostVoteService.upvote(self.bob, self.post)
        self.assertEqual(action, "created")
        self.assertEqual(vote.value, 1)
        self.assertEqual(
            PostVoteService.get_counts(self.post),
            {"upvotes": 1, "downvotes": 0, "score": 1},
        )

    def test_upvote_twice_toggles_off(self):
        PostVoteService.upvote(self.bob, self.post)
        vote, action = PostVoteService.upvote(self.bob, self.post)
        self.assertIsNone(vote)
        self.assertEqual(action, "removed")
        self.assertEqual(PostVoteService.get_score(self.post), 0)

    def test_switch_up_to_down(self):
        PostVoteService.upvote(self.bob, self.post)
        vote, action = PostVoteService.downvote(self.bob, self.post)
        self.assertEqual(action, "switched")
        self.assertEqual(vote.value, -1)
        self.assertEqual(
            PostVoteService.get_counts(self.post),
            {"upvotes": 0, "downvotes": 1, "score": -1},
        )

    def test_remove_vote(self):
        PostVoteService.downvote(self.bob, self.post)
        self.assertTrue(PostVoteService.remove_vote(self.bob, self.post))
        self.assertFalse(PostVoteService.remove_vote(self.bob, self.post))

    def test_invalid_value_rejected(self):
        with self.assertRaises(InvalidVoteError):
            PostVoteService.set_vote(self.bob, self.post, 0)
        with self.assertRaises(InvalidVoteError):
            PostVoteService.set_vote(self.bob, self.post, 5)

    def test_unique_user_post_enforced(self):
        PostVoteService.upvote(self.bob, self.post)
        self.assertEqual(
            PostVote.objects.filter(user=self.bob, post=self.post).count(), 1
        )

    def test_cache_invalidated_on_vote(self):
        # Warm the cache, then vote and expect fresh counts.
        self.assertEqual(PostVoteService.get_score(self.post), 0)
        PostVoteService.upvote(self.bob, self.post)
        self.assertEqual(PostVoteService.get_score(self.post), 1)
        PostVoteService.downvote(self.alice, self.post)
        self.assertEqual(PostVoteService.get_score(self.post), 0)

    def test_bulk_counts_and_user_votes(self):
        other = PostService.create_post(self.alice, self.media, title="Other")
        PostVoteService.upvote(self.bob, self.post)
        PostVoteService.downvote(self.bob, other)
        counts = PostVoteService.get_bulk_counts([self.post.id, other.id])
        self.assertEqual(counts[self.post.id]["score"], 1)
        self.assertEqual(counts[other.id]["score"], -1)
        user_votes = PostVoteService.get_bulk_user_votes(
            self.bob, [self.post.id, other.id]
        )
        self.assertEqual(user_votes, {self.post.id: 1, other.id: -1})


class PostServiceTests(TestCase):
    def setUp(self):
        cache.clear()
        self.alice = User.objects.create_user(
            username="alice", password="testpassword123"
        )
        self.bob = User.objects.create_user(username="bob", password="testpassword123")
        self.media = make_media()

    def test_update_by_author(self):
        post = PostService.create_post(self.alice, self.media, title="Old")
        updated = PostService.update_post(self.alice, post, title="New")
        self.assertEqual(updated.title, "New")

    def test_update_by_stranger_forbidden(self):
        post = PostService.create_post(self.alice, self.media, title="Old")
        with self.assertRaises(NotPostAuthorError):
            PostService.update_post(self.bob, post, title="Hijack")

    def test_delete_soft_deletes_and_keeps_children(self):
        top = PostService.create_post(self.alice, self.media, title="Top", body="b")
        PostService.reply(self.bob, top, body="child")
        PostService.delete_post(self.alice, top)
        top.refresh_from_db()
        self.assertTrue(top.is_deleted)
        self.assertEqual(top.title, "")
        self.assertEqual(top.body, "")
        self.assertEqual(Post.objects.filter(root=top).exclude(pk=top.pk).count(), 1)

    def test_detail_masks_deleted_content(self):
        post = PostService.create_post(self.alice, self.media, title="Top", body="b")
        PostService.delete_post(self.alice, post)
        data = PostService.detail(post)
        self.assertTrue(data["is_deleted"])
        self.assertEqual(data["title"], "")
        self.assertEqual(data["body"], "")

    def test_detail_embeds_vote_metadata(self):
        post = PostService.create_post(self.alice, self.media, title="Top")
        PostVoteService.upvote(self.bob, post)
        PostVoteService.downvote(self.alice, post)
        data = PostService.detail(post, self.bob)
        self.assertEqual(data["upvotes"], 1)
        self.assertEqual(data["downvotes"], 1)
        self.assertEqual(data["score"], 0)
        self.assertEqual(data["my_vote"], 1)
        self.assertAlmostEqual(data["hot"], hot_score(0, post.created_at))

    def test_thread_path_ordered(self):
        top = PostService.create_post(self.alice, self.media, title="Top")
        r1 = PostService.reply(self.bob, top, body="first")
        r2 = PostService.reply(self.bob, top, body="second")
        nested = PostService.reply(self.alice, r1, body="nested")
        items = PostService.thread(top, self.alice)
        self.assertEqual([i["id"] for i in items], [top.id, r1.id, nested.id, r2.id])
        self.assertEqual([i["depth"] for i in items], [0, 1, 2, 1])

    def test_feed_orderings(self):
        low = PostService.create_post(self.alice, self.media, title="low")
        high = PostService.create_post(self.alice, self.media, title="high")
        PostVoteService.upvote(self.bob, high)
        PostVoteService.upvote(self.alice, high)
        PostVoteService.downvote(self.bob, low)

        items_top, total = PostService.feed(self.media, sort="top")
        self.assertEqual(total, 2)
        self.assertEqual([i["id"] for i in items_top], [high.id, low.id])

        items_hot, _ = PostService.feed(self.media, sort="hot")
        self.assertEqual([i["id"] for i in items_hot], [high.id, low.id])

        items_new, _ = PostService.feed(self.media, sort="new")
        self.assertEqual(items_new[0]["id"], high.id)  # created last

    def test_feed_excludes_replies(self):
        top = PostService.create_post(self.alice, self.media, title="Top")
        PostService.reply(self.bob, top, body="reply")
        items, total = PostService.feed(self.media)
        self.assertEqual(total, 1)
        self.assertEqual(items[0]["id"], top.id)

    def test_depth_limit(self):
        post = PostService.create_post(self.alice, self.media, title="Top")
        for _ in range(10):
            post = PostService.reply(self.bob, post, body="down")
        with self.assertRaises(DepthLimitExceeded):
            PostService.reply(self.bob, post, body="too deep")


class PostAPITests(APITestCase):
    def setUp(self):
        cache.clear()
        self.alice = User.objects.create_user(
            username="alice", password="testpassword123"
        )
        self.bob = User.objects.create_user(username="bob", password="testpassword123")
        self.media = make_media()
        self.client = APIClient()
        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(self.alice)}"
        )

    def _auth_as(self, user):
        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(user)}"
        )

    def test_create_post(self):
        url = reverse("posts:create-post")
        res = self.client.post(
            url,
            {"media": self.media.id, "title": "Hello", "body": "world"},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res.data["title"], "Hello")
        self.assertEqual(res.data["depth"], 0)
        self.assertIsNotNone(res.data["path"])

    def test_create_post_unauthenticated(self):
        self.client.credentials()
        url = reverse("posts:create-post")
        res = self.client.post(
            url, {"media": self.media.id, "title": "Hi"}, format="json"
        )
        self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_reply_and_thread(self):
        top = PostService.create_post(self.alice, self.media, title="Top")
        res = self.client.post(
            reverse("posts:reply", args=[top.id]),
            {"body": "reply!"},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res.data["parent"], top.id)

        self.client.credentials()  # anonymous thread read
        thread = self.client.get(reverse("posts:thread", args=[top.id]))
        self.assertEqual(thread.status_code, status.HTTP_200_OK)
        self.assertEqual(len(thread.data), 2)

    def test_feed_public_with_sort(self):
        low = PostService.create_post(self.alice, self.media, title="low")
        high = PostService.create_post(self.alice, self.media, title="high")
        PostVoteService.upvote(self.bob, high)
        PostVoteService.downvote(self.bob, low)

        self.client.credentials()
        url = reverse("posts:feed", args=[self.media.id]) + "?sort=top"
        res = self.client.get(url)
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data["count"], 2)
        self.assertEqual(res.data["results"][0]["id"], high.id)

        bad = self.client.get(
            reverse("posts:feed", args=[self.media.id]) + "?sort=best"
        )
        self.assertEqual(bad.status_code, status.HTTP_400_BAD_REQUEST)

    def test_upvote_downvote_endpoints(self):
        post = PostService.create_post(self.alice, self.media, title="Top")
        self._auth_as(self.bob)

        up = self.client.post(reverse("reactions:post-upvote", args=[post.id]))
        self.assertEqual(up.status_code, status.HTTP_201_CREATED)
        self.assertEqual(up.data["score"], 1)
        self.assertEqual(up.data["user_vote"], 1)

        # Toggle off.
        up2 = self.client.post(reverse("reactions:post-upvote", args=[post.id]))
        self.assertEqual(up2.data["score"], 0)
        self.assertIsNone(up2.data["user_vote"])

        down = self.client.post(reverse("reactions:post-downvote", args=[post.id]))
        self.assertEqual(down.data["score"], -1)

        state = self.client.get(reverse("reactions:post-vote-state", args=[post.id]))
        self.assertEqual(state.data["downvotes"], 1)

        removed = self.client.delete(
            reverse("reactions:post-vote-remove", args=[post.id])
        )
        self.assertEqual(removed.data["score"], 0)

    def test_update_and_delete_author_only(self):
        post = PostService.create_post(self.alice, self.media, title="Top")
        self._auth_as(self.bob)
        forbidden = self.client.patch(
            reverse("posts:update", args=[post.id]),
            {"title": "Hijack"},
            format="json",
        )
        self.assertEqual(forbidden.status_code, status.HTTP_403_FORBIDDEN)

        self._auth_as(self.alice)
        ok = self.client.patch(
            reverse("posts:update", args=[post.id]),
            {"title": "Edited"},
            format="json",
        )
        self.assertEqual(ok.status_code, status.HTTP_200_OK)
        self.assertEqual(ok.data["title"], "Edited")

        deleted = self.client.delete(reverse("posts:delete", args=[post.id]))
        self.assertEqual(deleted.status_code, status.HTTP_200_OK)
        self.assertTrue(deleted.data["is_deleted"])


class PostFixtures:
    def setUp(self):
        super().setUp()
        cache.clear()
        self.addCleanup(cache.clear)
        self.author = User.objects.create_user(username="post_author")
        self.viewer = User.objects.create_user(username="post_viewer")
        self.other = User.objects.create_user(username="post_other")
        self.media = Media.objects.create(
            tmdb_id=901, media_type="movie", title="Movie"
        )
        self.post = PostService.create_post(self.author, self.media, title="Original")


class PostQuerySetTests(PostFixtures, TestCase):
    def test_model_manager_exposes_lazy_chainable_queryset_methods(self):
        with self.assertNumQueries(0):
            qs = Post.objects.for_author(self.author).with_counts().with_author()
            qs = qs.filter(pk=self.post.pk).newest()
            self.assertIsInstance(qs, PostQuerySet)
        self.assertEqual(list(qs.values_list("pk", flat=True)), [self.post.pk])

    def test_default_manager_does_not_hide_deleted_rows(self):
        PostService.delete_post(self.author, self.post)
        self.assertTrue(Post.objects.filter(pk=self.post.pk).exists())
        self.assertTrue(Post.objects.for_author(self.author).get().is_deleted)
        self.assertTrue(Post._base_manager.filter(pk=self.post.pk).exists())

    def test_counts_are_distinct_and_author_loading_avoids_extra_queries(self):
        PostService.reply(self.viewer, self.post, body="First")
        PostService.reply(self.other, self.post, body="Second")
        PostVoteService.upvote(self.author, self.post)
        PostVoteService.upvote(self.viewer, self.post)
        PostVoteService.downvote(self.other, self.post)
        with self.assertNumQueries(1):
            row = Post.objects.with_counts().with_author().get(pk=self.post.pk)
            self.assertEqual(row.author.username, self.author.username)
        self.assertEqual((row.upvotes, row.downvotes, row.replies_count), (2, 1, 2))

    def test_thread_queryset_is_scoped_path_ordered_and_further_filterable(self):
        first = PostService.reply(self.viewer, self.post, body="First")
        second = PostService.reply(self.viewer, self.post, body="Second")
        nested = PostService.reply(self.author, first, body="Nested")
        unrelated = PostService.create_post(self.author, self.media, title="Unrelated")
        qs = Post.objects.in_thread(self.post.pk).with_counts().with_author()
        self.assertEqual(
            [row.pk for row in qs], [self.post.pk, first.pk, nested.pk, second.pk]
        )
        self.assertEqual(
            list(qs.for_author(self.viewer).values_list("pk", flat=True)),
            [first.pk, second.pk],
        )
        self.assertEqual(
            list(Post.objects.in_thread(unrelated.pk).values_list("pk", flat=True)),
            [unrelated.pk],
        )

    def test_media_feed_queryset_keeps_deleted_roots_but_excludes_replies(self):
        PostService.reply(self.viewer, self.post, body="Reply")
        other_root = PostService.create_post(self.author, self.media, title="Second")
        tv = Media.objects.create(tmdb_id=902, media_type="tv", title="TV")
        PostService.create_post(self.author, tv, title="Unrelated")
        PostService.delete_post(self.author, self.post)
        qs = Post.objects.top_level_for_media(self.media).order_by("pk")
        self.assertEqual(
            list(qs.values_list("pk", flat=True)), [self.post.pk, other_root.pk]
        )

    def test_ranked_queryset_computes_counts_and_preserves_score_newness_order(self):
        second = PostService.create_post(self.author, self.media, title="Second")
        third = PostService.create_post(self.author, self.media, title="Third")
        now = timezone.now()
        for row, hours in ((self.post, 3), (second, 1), (third, 2)):
            Post.objects.filter(pk=row.pk).update(
                created_at=now - timedelta(hours=hours)
            )
        PostVoteService.upvote(self.viewer, self.post)
        PostVoteService.upvote(self.viewer, third)
        with self.assertNumQueries(1):
            ranked = list(
                Post.objects.top_level_for_media(self.media).top_ranked().with_author()
            )
            self.assertTrue(
                all(row.author.username == self.author.username for row in ranked)
            )
        self.assertEqual(
            [row.pk for row in ranked], [third.pk, self.post.pk, second.pk]
        )
        self.assertEqual([row.score for row in ranked], [1, 1, 0])
        self.assertEqual(
            list(Post.objects.newest().values_list("pk", flat=True)),
            [second.pk, third.pk, self.post.pk],
        )

    def test_movie_comments_queryset_keeps_media_metadata_tv_and_pk_tie_breaker(self):
        tv = Media.objects.create(tmdb_id=902, media_type="tv", title="TV")
        tv_post = PostService.create_post(self.author, tv, title="TV")
        reply = PostService.reply(self.author, self.post, body="Movie reply")
        PostService.create_post(self.viewer, self.media, title="Other author")
        PostService.delete_post(self.author, self.post)
        Post.objects.filter(pk__in=[tv_post.pk, reply.pk]).update(
            created_at=timezone.now()
        )
        qs = Post.objects.movie_comments_by(self.author)
        self.assertEqual(list(qs.values_list("pk", flat=True)), [reply.pk])
        with self.assertNumQueries(1):
            rows = list(
                Post.objects.movie_comments_by(self.author, include_tv=True)
                .with_counts()
                .with_author()
            )
            self.assertEqual([row.pk for row in rows], [reply.pk, tv_post.pk])
            self.assertEqual([row.media.title for row in rows], ["Movie", "TV"])
            self.assertTrue(
                all(row.author.username == self.author.username for row in rows)
            )

    def test_hot_feed_ranks_only_the_bounded_score_ordered_candidates(self):
        newest = PostService.create_post(self.author, self.media, title="Newest")
        middle = PostService.create_post(self.author, self.media, title="Middle")
        now = timezone.now()
        for row, days in ((self.post, 3), (newest, 0), (middle, 1)):
            Post.objects.filter(pk=row.pk).update(created_at=now - timedelta(days=days))
        PostVoteService.upvote(self.author, self.post)
        PostVoteService.upvote(self.viewer, self.post)
        PostVoteService.upvote(self.viewer, middle)
        with patch("apps.posts.services.THREAD_NODE_LIMIT", 2):
            items, total = PostService.feed(self.media, sort="hot")
            self.assertEqual(total, 3)
            self.assertEqual([item["id"] for item in items], [middle.pk, self.post.pk])
            self.assertEqual(
                PostService.feed(self.media, sort="hot", offset=1)[0][0]["id"],
                self.post.pk,
            )
            self.assertEqual(
                [item["id"] for item in PostService.feed(self.media, sort="new")[0]],
                [newest.pk, middle.pk, self.post.pk],
            )


class PostContractTests(PostFixtures, TestCase):
    def test_multiple_votes_and_children_are_counted_distinctly_everywhere(self):
        PostService.reply(self.viewer, self.post, body="First")
        PostService.reply(self.other, self.post, body="Second")
        PostVoteService.upvote(self.viewer, self.post)
        PostVoteService.upvote(self.author, self.post)
        PostVoteService.downvote(self.other, self.post)
        payloads = [
            PostService.detail(self.post),
            PostService.thread(self.post)[0],
            PostService.feed(self.media)[0][0],
            next(
                p
                for p in PostService.list_by_author(self.author)[0]
                if p["id"] == self.post.pk
            ),
        ]
        for payload in payloads:
            self.assertEqual(
                [
                    payload[k]
                    for k in ("upvotes", "downvotes", "score", "replies_count")
                ],
                [2, 1, 1, 2],
            )

    def test_noop_update_and_repeated_delete_preserve_timestamp_and_events(self):
        timestamp = self.post.updated_at
        events = Activity.objects.count()
        self.assertEqual(
            PostService.update_post(self.author, self.post).updated_at, timestamp
        )
        self.assertEqual(Activity.objects.count(), events)
        deleted = PostService.delete_post(self.author, self.post)
        events = Activity.objects.count()
        again = PostService.delete_post(self.author, deleted)
        self.assertEqual(again.updated_at, deleted.updated_at)
        self.assertEqual(Activity.objects.count(), events)
        with self.assertRaises(InvalidPostDataError):
            PostService.update_post(self.author, deleted, title="Restore")

    def test_activity_failure_rolls_back_mutations_and_notifications(self):
        operations = (
            lambda: PostService.create_post(
                self.author, self.media, title="@post_viewer"
            ),
            lambda: PostService.reply(self.viewer, self.post, body="@post_other reply"),
            lambda: PostService.update_post(self.author, self.post, title="Changed"),
            lambda: PostService.delete_post(self.author, self.post),
        )
        events = Activity.objects.count()
        for operation in operations:
            with self.subTest(operation=operation):
                with patch("apps.posts.services.log", side_effect=RuntimeError):
                    with self.assertRaises(RuntimeError):
                        operation()
                self.post.refresh_from_db()
                self.assertEqual(self.post.title, "Original")
                self.assertFalse(self.post.is_deleted)
                self.assertEqual(Post.objects.count(), 1)
                self.assertEqual(Activity.objects.count(), events)
                self.assertFalse(Notification.objects.exists())

    def test_deleted_parent_still_accepts_reply_without_reply_notification(self):
        PostService.delete_post(self.author, self.post)
        reply = PostService.reply(self.viewer, self.post, body="@post_other hello")
        self.assertEqual(reply.root_id, self.post.pk)
        self.assertFalse(Notification.objects.exists())
        self.assertEqual(
            [p["id"] for p in PostService.thread(reply)], [self.post.pk, reply.pk]
        )

    def test_metadata_saves_do_not_notify_but_content_edits_do(self):
        reply = PostService.reply(
            self.viewer, self.post, body="@post_author @post_other hello"
        )
        self.assertEqual(Notification.objects.filter(event_type="reply").count(), 1)
        reply.save(update_fields=["path", "root"])
        self.assertEqual(Notification.objects.count(), 1)
        PostService.update_post(
            self.viewer, reply, body="@post_author @post_other edited"
        )
        self.assertEqual(Notification.objects.count(), 2)
        self.assertEqual(
            Notification.objects.get(event_type="post_updated").recipient_id,
            self.author.pk,
        )
        event = Activity.objects.filter(event_type=EventType.POST_CREATED).first()
        self.assertEqual(
            event.properties,
            {
                "post_id": reply.pk,
                "parent_id": self.post.pk,
                "root_id": self.post.pk,
                "media_id": self.media.pk,
            },
        )

    def test_hot_formula_covers_positive_zero_negative_and_rounding(self):
        created = timezone.now()
        for score, logarithm in ((100, 2), (0, 0), (-100, -2), (1, 0), (-1, 0)):
            self.assertEqual(
                hot_score(score, created),
                round(logarithm + created.timestamp() / 45000, 7),
            )

    def test_hot_candidate_limit_thread_limit_and_deleted_visibility(self):
        second = PostService.create_post(self.author, self.media, title="Second")
        PostService.reply(self.viewer, self.post, body="Reply")
        PostService.delete_post(self.author, self.post)
        with patch("apps.posts.services.THREAD_NODE_LIMIT", 1):
            self.assertEqual(len(PostService.thread(self.post)), 1)
            items, total = PostService.feed(self.media, sort="hot")
            self.assertEqual((len(items), total), (1, 2))
            self.assertEqual(PostService.feed(self.media, offset=1)[0], [])
        items, _ = PostService.feed(self.media, sort="new")
        self.assertEqual([p["id"] for p in items], [second.pk, self.post.pk])
        self.assertTrue(items[1]["is_deleted"])
        self.assertEqual(items[1]["title"], "")

    def test_top_ties_keep_newest_first_and_pagination_counts_all_roots(self):
        newer = PostService.create_post(self.author, self.media, title="Newer")
        Post.objects.filter(pk=self.post.pk).update(
            created_at=timezone.now() - timedelta(days=1)
        )
        items, total = PostService.feed(self.media, sort="top", limit=1, offset=1)
        self.assertEqual(total, 2)
        self.assertEqual([p["id"] for p in items], [self.post.pk])
        self.assertEqual(PostService.feed(self.media, sort="top")[0][0]["id"], newer.pk)

    def test_movie_listing_keeps_metadata_replies_tv_and_privacy_rules(self):
        tv = Media.objects.create(tmdb_id=902, media_type="tv", title="TV")
        PostService.create_post(self.author, tv, title="TV comment")
        reply = PostService.reply(self.author, self.post, body="Movie reply")
        items, total = PostService.list_movies_by_author(self.author)
        self.assertEqual(total, 2)
        self.assertEqual(items[0]["id"], reply.pk)
        self.assertEqual(items[0]["media_title"], "Movie")
        self.assertIsNone(items[0]["media_year"])
        self.assertEqual(
            PostService.list_movies_by_author(self.author, include_tv=True)[1], 3
        )
        self.author.is_private = True
        self.author.save(update_fields=["is_private"])
        from django.core.exceptions import PermissionDenied

        with self.assertRaises(PermissionDenied):
            PostService.list_movies_by_author(self.author, viewer=self.viewer)
        self.assertEqual(
            PostService.list_movies_by_author(self.author, viewer=self.author)[1], 2
        )
        self.author.is_private = False
        self.author.save(update_fields=["is_private"])
        for blocker, blocked in (
            (self.author, self.viewer),
            (self.viewer, self.author),
        ):
            block = Block.objects.create(blocker=blocker, blocked=blocked)
            with self.assertRaises(PermissionDenied):
                PostService.list_movies_by_author(self.author, viewer=self.viewer)
            block.delete()
        self.assertEqual(PostService.detail(self.post, self.viewer)["id"], self.post.pk)


class PostQueryAPITests(PostFixtures, TestCase):
    def setUp(self):
        super().setUp()
        self.client = APIClient()
        self.client.force_authenticate(self.author)

    def test_feed_query_errors_keep_original_shape_messages_and_precedence(self):
        cases = [
            ({"limit": "bad", "sort": "bad"}, "limit and offset must be integers."),
            ({"limit": "1.0"}, "limit and offset must be integers."),
            ({"offset": "\x00"}, "limit and offset must be integers."),
            ({"sort": "bad", "limit": 0}, "sort must be one of: hot, top, new."),
            ({"sort": ""}, "sort must be one of: hot, top, new."),
            ({"limit": 0}, "limit must be between 1 and 100."),
            ({"limit": 101}, "limit must be between 1 and 100."),
            ({"offset": -1}, "offset must be >= 0."),
        ]
        for params, error in cases:
            with self.subTest(params=params):
                result = self.client.get(
                    reverse("posts:feed", args=[self.media.pk]), params
                )
                self.assertEqual(result.status_code, 400)
                self.assertEqual(result.data, {"error": error})

    def test_mine_keeps_clamping_zero_fallback_and_python_integer_parsing(self):
        for index in range(22):
            PostService.create_post(self.author, self.media, title=str(index))
        url = reverse("posts:my-posts")
        for params, expected in (
            ({}, 20),
            ({"limit": 0}, 20),
            ({"limit": -1}, 1),
            ({"limit": 101, "offset": -10}, 23),
            ({"limit": "1_0"}, 10),
            ({"limit": "+2"}, 2),
        ):
            with self.subTest(params=params):
                result = self.client.get(url, params)
                self.assertEqual(result.status_code, 200)
                self.assertEqual(result.data["count"], 23)
                self.assertEqual(len(result.data["results"]), expected)
        result = self.client.get(url, {"limit": "bad"})
        self.assertEqual(result.status_code, 400)
        self.assertEqual(result.data, {"error": "limit and offset must be integers."})

    def test_movie_listing_still_strict_and_detail_thread_remain_public(self):
        for params in ({"limit": 0}, {"limit": 101}, {"offset": -1}):
            result = self.client.get(
                reverse("posts:user-movie-posts", args=[self.author.username]), params
            )
            self.assertEqual(result.status_code, 400)
        self.client.force_authenticate(None)
        for name in ("posts:detail", "posts:thread"):
            self.assertEqual(
                self.client.get(reverse(name, args=[self.post.pk])).status_code, 200
            )

    def test_scoped_schema_has_nine_operations_and_correct_page_shapes(self):
        from django.urls import include, path

        schema = SchemaGenerator(
            patterns=[path("posts/", include("apps.posts.urls"))]
        ).get_schema(public=True)
        operations = [
            (route, method, spec)
            for route, value in schema["paths"].items()
            for method, spec in value.items()
            if method in ("get", "post", "patch", "delete")
        ]
        self.assertEqual(len(operations), 9)
        for route in ("/posts/me/", "/posts/media/{media_id}/feed/"):
            spec = schema["paths"][route]["get"]["responses"]["200"]["content"][
                "application/json"
            ]["schema"]
            self.assertEqual(spec["$ref"], "#/components/schemas/PostPage")
        page = schema["components"]["schemas"]["PostPage"]
        self.assertEqual(set(page["properties"]), {"count", "results"})


class PostCacheTests(PostFixtures, TransactionTestCase):
    def test_committed_mutations_refresh_detail_thread_and_all_feed_variants(self):
        self.assertEqual(PostService.detail(self.post)["title"], "Original")
        PostService.thread(self.post)
        for sort in ("hot", "top", "new"):
            PostService.feed(self.media, sort=sort)
        PostService.update_post(self.author, self.post, title="Edited")
        self.assertEqual(PostService.detail(self.post)["title"], "Edited")
        reply = PostService.reply(self.viewer, self.post, body="Reply")
        self.assertEqual(PostService.detail(self.post)["replies_count"], 1)
        self.assertEqual(len(PostService.thread(reply)), 2)
        for sort in ("hot", "top", "new"):
            self.assertEqual(
                PostService.feed(self.media, sort=sort)[0][0]["title"], "Edited"
            )
        PostService.delete_post(self.author, self.post)
        self.assertTrue(PostService.detail(self.post)["is_deleted"])
        self.assertTrue(PostService.thread(self.post)[0]["is_deleted"])
        self.assertTrue(PostService.feed(self.media)[0][0]["is_deleted"])

    def test_user_votes_never_leak_through_shared_cached_payloads(self):
        PostVoteService.upvote(self.viewer, self.post)
        PostVoteService.downvote(self.other, self.post)
        for read in (
            lambda user: [PostService.detail(self.post, user)],
            lambda user: PostService.thread(self.post, user),
            lambda user: PostService.feed(self.media, user=user)[0],
        ):
            for user, expected in (
                (self.viewer, 1),
                (self.other, -1),
                (None, None),
                (self.author, None),
            ):
                self.assertEqual(read(user)[0]["my_vote"], expected)
            data = read(None)
            data[0]["title"] = "Caller mutated"
            self.assertEqual(read(None)[0]["title"], "Original")

    def test_invalidation_waits_for_outer_commit_and_reply_deduplicates_scopes(self):
        key = namespace_key(CACHE_PREFIX, f"post:{self.post.pk}")
        before = cache.get(key)
        with patch("core.cache.cache_set", wraps=cache.set) as writes:
            with transaction.atomic():
                PostService.reply(self.viewer, self.post, body="Reply")
                self.assertEqual(writes.call_count, 0)
                self.assertEqual(cache.get(key), before)
                self.assertEqual(PostService.detail(self.post)["replies_count"], 1)
                self.assertEqual(writes.call_count, 0)
        self.assertNotEqual(cache.get(key), before)
        self.assertEqual(writes.call_count, 4)
        self.assertEqual(len({call.args[0] for call in writes.call_args_list}), 4)

    def test_rollback_keeps_warm_caches_and_never_publishes_transaction_reads(self):
        PostService.detail(self.post)
        PostService.thread(self.post)
        PostService.feed(self.media)
        key = namespace_key(CACHE_PREFIX, f"post:{self.post.pk}")
        before = cache.get(key)
        events = Activity.objects.count()
        with self.assertRaises(RuntimeError):
            with transaction.atomic():
                PostService.update_post(self.author, self.post, title="Uncommitted")
                self.assertEqual(PostService.detail(self.post)["title"], "Uncommitted")
                self.assertEqual(
                    PostService.thread(self.post)[0]["title"], "Uncommitted"
                )
                self.assertEqual(
                    PostService.feed(self.media)[0][0]["title"], "Uncommitted"
                )
                raise RuntimeError("rollback")
        self.assertEqual(cache.get(key), before)
        self.assertEqual(Activity.objects.count(), events)
        with self.assertNumQueries(0):
            self.assertEqual(PostService.detail(self.post)["title"], "Original")
            self.assertEqual(PostService.thread(self.post)[0]["title"], "Original")
        self.assertEqual(PostService.feed(self.media)[0][0]["title"], "Original")

    def test_cache_miss_inside_rolled_back_transaction_does_not_publish(self):
        cache.clear()
        with self.assertRaises(RuntimeError):
            with transaction.atomic():
                PostService.update_post(self.author, self.post, title="Transient")
                self.assertEqual(PostService.detail(self.post)["title"], "Transient")
                PostService.thread(self.post)
                PostService.feed(self.media)
                raise RuntimeError("rollback")
        self.assertEqual(PostService.detail(self.post)["title"], "Original")
        self.assertEqual(PostService.thread(self.post)[0]["title"], "Original")
        self.assertEqual(PostService.feed(self.media)[0][0]["title"], "Original")

    def test_vote_transitions_refresh_every_posts_and_vote_cache(self):
        for operation, score in (
            (PostVoteService.upvote, 1),
            (PostVoteService.downvote, -1),
            (PostVoteService.remove_vote, 0),
            (PostVoteService.upvote, 1),
            (PostVoteService.upvote, 0),
        ):
            PostService.detail(self.post)
            PostService.thread(self.post)
            for sort in ("hot", "top", "new"):
                PostService.feed(self.media, sort=sort)
            PostVoteService.get_bulk_counts([self.post.pk])
            operation(self.viewer, self.post)
            self.assertEqual(PostService.detail(self.post)["score"], score)
            self.assertEqual(PostService.thread(self.post)[0]["score"], score)
            for sort in ("hot", "top", "new"):
                self.assertEqual(
                    PostService.feed(self.media, sort=sort)[0][0]["score"], score
                )
            self.assertEqual(PostVoteService.get_counts(self.post)["score"], score)
            self.assertEqual(PostVoteService.get_score(self.post), score)
            self.assertEqual(
                PostVoteService.get_bulk_counts([self.post.pk])[self.post.pk]["score"],
                score,
            )

    def test_vote_rollback_uses_database_locally_and_keeps_committed_cache(self):
        PostVoteService.get_counts(self.post)
        PostService.detail(self.post)
        with self.assertRaises(RuntimeError):
            with transaction.atomic():
                PostVoteService.upvote(self.viewer, self.post)
                self.assertEqual(PostVoteService.get_counts(self.post)["score"], 1)
                self.assertEqual(
                    PostVoteService.get_bulk_counts([self.post.pk])[self.post.pk][
                        "score"
                    ],
                    1,
                )
                self.assertEqual(PostService.detail(self.post)["score"], 1)
                raise RuntimeError("rollback")
        with self.assertNumQueries(0):
            self.assertEqual(PostVoteService.get_counts(self.post)["score"], 0)
            self.assertEqual(PostService.detail(self.post)["score"], 0)
        self.assertFalse(PostVote.objects.exists())
        self.assertFalse(Notification.objects.exists())

    def test_late_vote_cache_reader_cannot_refill_current_namespace(self):
        def stale_fill(key, timeout, loader):
            value = loader()
            PostVoteService.upvote(self.viewer, self.post)
            cache.set(key, value, timeout)
            return value

        with patch("core.cache.cached", side_effect=stale_fill):
            self.assertEqual(PostVoteService.get_counts(self.post)["score"], 0)
        self.assertEqual(PostVoteService.get_counts(self.post)["score"], 1)
        self.assertEqual(PostService.detail(self.post)["score"], 1)

    def test_late_bulk_vote_reader_keeps_original_namespace_key(self):
        original_set = cache.set
        fired = False

        def late_set(key, value, timeout):
            nonlocal fired
            if not fired:
                fired = True
                PostVoteService.upvote(self.viewer, self.post)
            original_set(key, value, timeout)

        with patch("apps.reactions.services.cache_set", side_effect=late_set):
            self.assertEqual(
                PostVoteService.get_bulk_counts([self.post.pk])[self.post.pk]["score"],
                0,
            )
        self.assertEqual(PostVoteService.get_counts(self.post)["score"], 1)

    def test_real_concurrent_reader_cannot_refill_new_detail_thread_or_feed_namespace(
        self,
    ):
        for read in (
            lambda: PostService.detail(self.post),
            lambda: PostService.thread(self.post)[0],
            lambda: PostService.feed(self.media)[0][0],
        ):
            PostService.update_post(self.author, self.post, title="Before")
            loaded, committed = Event(), Event()

            def slow_cached(key, timeout, loader):
                def slow_loader():
                    value = loader()
                    loaded.set()
                    if not committed.wait(10):
                        raise AssertionError("Writer did not commit")
                    return value

                return cached(key, timeout, slow_loader)

            def reader():
                close_old_connections()
                try:
                    return read()
                finally:
                    close_old_connections()

            with patch("core.cache.cached", side_effect=slow_cached):
                with ThreadPoolExecutor(max_workers=1) as pool:
                    future = pool.submit(reader)
                    try:
                        self.assertTrue(loaded.wait(10))
                        PostService.update_post(self.author, self.post, title="After")
                    finally:
                        committed.set()
                    self.assertEqual(future.result(timeout=10)["title"], "Before")
            self.assertEqual(read()["title"], "After")

    def test_cache_outage_does_not_break_writes_reads_or_vote_results(self):
        with (
            patch("core.cache.cache.get", side_effect=ConnectionError),
            patch("core.cache.cache.set", side_effect=ConnectionError),
        ):
            PostService.update_post(self.author, self.post, title="Offline")
            PostVoteService.upvote(self.viewer, self.post)
            self.assertEqual(PostService.detail(self.post)["score"], 1)
            self.assertEqual(PostService.thread(self.post)[0]["title"], "Offline")
            self.assertEqual(PostService.feed(self.media)[0][0]["score"], 1)
            self.assertEqual(
                PostVoteService.get_bulk_counts([self.post.pk])[self.post.pk]["score"],
                1,
            )

    def test_invalidation_accepts_missing_ids_and_deleted_model_snapshots(self):
        PostService.detail(self.post)
        PostService.thread(self.post)
        snapshot = Post(
            pk=self.post.pk, root_id=self.post.root_id, media_id=self.media.pk
        )
        self.post.delete()
        PostService.invalidate_post(snapshot)
        PostService.invalidate_post(snapshot.pk)
        self.assertEqual(PostService.thread(snapshot), [])
        self.assertEqual(PostService.feed(self.media), ([], 0))
