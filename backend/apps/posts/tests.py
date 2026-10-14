from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient, APITestCase
from rest_framework_simplejwt.tokens import AccessToken

from apps.media.models import Media
from apps.posts.exceptions import (
    DepthLimitExceeded,
    InvalidPostDataError,
    NotPostAuthorError,
)
from apps.posts.models import Post
from apps.posts.services import PostService, hot_score
from apps.reactions.exceptions import InvalidVoteError
from apps.reactions.models import PostVote
from apps.reactions.services import PostVoteService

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
