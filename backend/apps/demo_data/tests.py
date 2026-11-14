from io import StringIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.contenttypes.models import ContentType
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from apps.ai_gateway.models import Interaction
from apps.chat.models import Conversation, Message
from apps.demo_data.models import SeedBatch, SeedRecord
from apps.demo_data.services import DemoSeeder, batch_counts, cleanup_demo, seed_demo
from apps.media.models import Media
from apps.notifications.models import Notification
from apps.posts.models import Post
from apps.preferences.models import MediaPreference
from apps.preferences.services import MediaPreferenceService
from apps.reactions.models import PostVote
from apps.social.models import Follow
from apps.watchlists.models import Watchlist, WatchlistItem

User = get_user_model()


class DemoDataTests(TestCase):
    def test_seed_populates_coherent_data_without_external_delivery(self):
        with (
            patch("httpx.Client") as http,
            patch("boto3.client") as s3,
            patch("django.core.mail.send_mail") as mail,
        ):
            batch, created = seed_demo("demo-check", users=4)
        self.assertTrue(created)
        http.assert_not_called()
        s3.assert_not_called()
        mail.assert_not_called()
        self.assertEqual(Interaction.objects.count(), 0)
        self.assertEqual(User.objects.count(), 4)
        self.assertEqual(Watchlist.objects.count(), 12)
        self.assertEqual(Watchlist.objects.public().count(), 8)
        self.assertGreater(Message.objects.count(), 0)
        self.assertGreater(Notification.objects.count(), 0)
        vote_alerts = Notification.objects.filter(
            event_type__in=[Notification.Type.UPVOTE, Notification.Type.DOWNVOTE]
        )
        self.assertCountEqual(
            vote_alerts.values_list(
                "recipient_id", "actor_id", "object_id", "event_type"
            ),
            [
                (
                    vote.post.author_id,
                    vote.user_id,
                    str(vote.post_id),
                    "upvote" if vote.value == 1 else "downvote",
                )
                for vote in PostVote.objects.select_related("post")
            ],
        )
        for record in batch.records.all():
            self.assertIsNotNone(record.target, str(record))
        for user in User.objects.all():
            self.assertFalse(user.has_usable_password())
            self.assertFalse(user.is_staff)
            self.assertFalse(user.is_superuser)
            self.assertTrue(user.is_email_verified)
            self.assertEqual(
                user.followers_count, Follow.objects.filter(following=user).count()
            )
            self.assertEqual(
                user.following_count, Follow.objects.filter(follower=user).count()
            )
            self.assertEqual(user.watchlists.filter(is_default=True).count(), 1)
        for post in Post.objects.select_related("parent", "root"):
            self.assertEqual(post.media_id, post.root.media_id)
            if post.parent_id:
                self.assertEqual(post.depth, post.parent.depth + 1)
                self.assertEqual(post.path, f"{post.parent.path}/{post.pk:08d}")
                self.assertGreaterEqual(post.created_at, post.parent.created_at)
            else:
                self.assertEqual(post.root_id, post.pk)
                self.assertEqual(post.path, f"{post.pk:08d}")
        for item in WatchlistItem.objects.select_related("watchlist"):
            self.assertGreaterEqual(item.added_at, item.watchlist.created_at)
            self.assertLessEqual(item.updated_at, item.watchlist.updated_at)

    def test_repeat_seed_is_noop_and_cleanup_tombstone_prevents_repopulation(self):
        batch, _ = seed_demo("repeat", users=2)
        counts = batch_counts(batch)
        call_command("seed_demo", label="repeat", users=20, stdout=StringIO())
        self.assertEqual(batch_counts(batch), counts)
        cleanup_demo("repeat", prune_media=True)
        call_command("seed_demo", label="repeat", stdout=StringIO())
        self.assertEqual(User.objects.count(), 0)
        self.assertEqual(Post.objects.count(), 0)
        self.assertEqual(Media.objects.count(), 0)
        self.assertEqual(SeedRecord.objects.count(), 0)
        self.assertIsNotNone(SeedBatch.objects.get(label="repeat").cleaned_at)

    def test_failure_rolls_back_the_entire_batch(self):
        with patch.object(
            DemoSeeder, "create_posts", side_effect=RuntimeError("fixture failed")
        ):
            with self.assertRaisesRegex(RuntimeError, "fixture failed"):
                seed_demo("broken", users=2)
        self.assertFalse(SeedBatch.objects.exists())
        self.assertFalse(SeedRecord.objects.exists())
        self.assertFalse(User.objects.exists())
        self.assertFalse(Media.objects.exists())

    def test_cleanup_preserves_real_content_reused_media_and_follow_counters(self):
        real = User.objects.create_user(username="real", email="real@example.test")
        reused = Media.objects.create(
            tmdb_id=27205, media_type="movie", title="Existing metadata"
        )
        MediaPreference.objects.create(user=real, media=reused, rate=4.0)
        self.assertEqual(MediaPreferenceService.rate_count(reused), 1)
        with self.captureOnCommitCallbacks(execute=True):
            batch, _ = seed_demo("cleanup", users=2)
        self.assertGreater(MediaPreferenceService.rate_count(reused), 1)
        self.assertEqual(Media.objects.get(pk=reused.pk).title, "Existing metadata")
        media_type = ContentType.objects.get_for_model(Media)
        self.assertFalse(
            batch.records.filter(content_type=media_type, object_id=reused.pk).exists()
        )
        other = Media.objects.exclude(pk=reused.pk).first()
        real_list = Watchlist.objects.get(user=real, is_default=True)
        real_item = WatchlistItem.objects.create(watchlist=real_list, media=other)
        real_post = Post.objects.create(
            author=real,
            media=other,
            title="Keep this",
            body="Real discussion",
            path="",
            depth=0,
        )
        real_post.root = real_post
        real_post.path = f"{real_post.pk:08d}"
        real_post.save(update_fields=["root", "path"])
        demo_user = User.objects.exclude(pk=real.pk).first()
        Follow.objects.create(follower=real, following=demo_user)
        Follow.objects.create(follower=demo_user, following=real)
        with self.captureOnCommitCallbacks(execute=True):
            _, kept = cleanup_demo("cleanup", prune_media=True)
        self.assertEqual(MediaPreferenceService.rate_count(reused), 1)
        real.refresh_from_db()
        self.assertEqual(User.objects.count(), 1)
        self.assertEqual(real.followers_count, 0)
        self.assertEqual(real.following_count, 0)
        self.assertTrue(WatchlistItem.objects.filter(pk=real_item.pk).exists())
        self.assertTrue(Post.objects.filter(pk=real_post.pk).exists())
        self.assertTrue(Media.objects.filter(pk=reused.pk).exists())
        self.assertIn(other.pk, kept)
        self.assertFalse(Conversation.objects.exists())
        self.assertFalse(Message.objects.exists())
        self.assertFalse(MediaPreference.objects.exclude(user=real).exists())
        self.assertFalse(PostVote.objects.exists())
        # A later prune can still find the retained seed-owned catalogue row.
        real_post.delete()
        real_item.delete()
        cleanup_demo("cleanup", prune_media=True)
        self.assertFalse(Media.objects.filter(pk=other.pk).exists())
        self.assertTrue(Media.objects.filter(pk=reused.pk).exists())

    def test_cleanup_is_scoped_to_one_batch_and_shared_media_is_retained(self):
        first, _ = seed_demo("first", users=2)
        second, _ = seed_demo("second", users=2)
        second_counts = batch_counts(second)
        cleanup_demo(first.label, prune_media=True)
        self.assertEqual(batch_counts(second), second_counts)
        self.assertEqual(User.objects.count(), 2)
        self.assertEqual(Media.objects.count(), 16)
        for record in second.records.all():
            self.assertIsNotNone(record.target)

    def test_dry_run_and_default_cleanup_keep_the_catalogue(self):
        batch, _ = seed_demo("dry", users=2)
        before = batch_counts(batch)
        call_command(
            "cleanup_seed",
            label="dry",
            dry_run=True,
            prune_media=True,
            stdout=StringIO(),
        )
        self.assertEqual(before, batch_counts(batch))
        self.assertEqual(User.objects.count(), 2)
        self.assertIsNone(SeedBatch.objects.get(pk=batch.pk).cleaned_at)
        call_command("cleanup_seed", label="dry", stdout=StringIO())
        self.assertEqual(User.objects.count(), 0)
        self.assertEqual(Media.objects.count(), 16)

    def test_password_is_opt_in_and_existing_username_is_never_adopted(self):
        user = User.objects.create_user(username="demo_taken_maya")
        with self.assertRaises(CommandError):
            seed_demo("taken", users=2)
        self.assertTrue(User.objects.filter(pk=user.pk).exists())
        self.assertFalse(SeedBatch.objects.exists())
        seed_demo("login", users=2, password="demo-secret-for-test")
        demo = User.objects.get(username="demo_login_maya")
        self.assertTrue(demo.check_password("demo-secret-for-test"))

    def test_command_rejects_invalid_labels_and_sizes(self):
        for options in ({"label": "Invalid label"}, {"users": 1}, {"users": 1001}):
            with self.subTest(options=options), self.assertRaises(CommandError):
                call_command("seed_demo", stdout=StringIO(), **options)
        with self.assertRaises(CommandError):
            call_command("cleanup_seed", label="missing", stdout=StringIO())
