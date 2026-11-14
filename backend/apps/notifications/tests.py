import threading
from contextlib import redirect_stderr
from datetime import timedelta
from io import StringIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.contenttypes.models import ContentType
from django.db import IntegrityError, connection, connections, transaction
from django.db.migrations.executor import MigrationExecutor
from django.http import Http404
from django.test import (
    SimpleTestCase,
    TestCase,
    TransactionTestCase,
    override_settings,
    skipUnlessDBFeature,
)
from django.urls import include, path, reverse
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from apps.activity.choices import EventType
from apps.activity.models import Activity
from apps.gdpr.models import ExportRequest
from apps.gdpr.services.collector import ExportCollectorService
from apps.media.models import Media
from apps.notifications.models import Notification
from apps.notifications.serializers import NotificationSerializer
from apps.notifications.services import NotificationService
from apps.notifications.tasks import (
    notify_export_link_emailed,
    purge_read_notifications,
)
from apps.posts.models import Post
from apps.posts.services import PostService
from apps.reactions.models import PostVote
from apps.reactions.services import PostVoteService
from apps.social.models import Block, Follow
from apps.social.services.follow import FollowService

User = get_user_model()


class NotificationTestCase(TestCase):
    def setUp(self):
        self.alice = User.objects.create_user(
            username="alice", password="testpassword123"
        )
        self.bob = User.objects.create_user(username="bob", password="testpassword123")
        self.carl = User.objects.create_user(
            username="carl", password="testpassword123"
        )
        self.media = Media.objects.create(
            tmdb_id=550, media_type="movie", title="Fight Club"
        )
        self.post = PostService.create_post(
            self.alice, self.media, title="The ending", body="My take"
        )
        self.client = APIClient()
        self.authenticate(self.alice)

    def authenticate(self, user):
        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(user)}"
        )

    def upvote_notification(self):
        return NotificationService.notify(
            self.alice, self.bob, Notification.Type.UPVOTE, self.post
        )

    def inbox(self):
        return self.client.get(reverse("notifications-list"))


class NotificationTriggerTests(NotificationTestCase):
    def test_follow_creates_notification_once(self):
        FollowService.follow_user(self.bob, self.alice)
        FollowService.follow_user(self.bob, self.alice)
        alert = Notification.objects.get()
        self.assertEqual(alert.recipient, self.alice)
        self.assertEqual(alert.actor, self.bob)
        self.assertEqual(alert.target, self.bob)
        self.assertEqual(alert.event_type, Notification.Type.FOLLOW)

    def test_unfollow_refollow_does_not_spam(self):
        follow = Follow.objects.create(follower=self.bob, following=self.alice)
        follow.delete()
        Follow.objects.create(follower=self.bob, following=self.alice)
        self.assertEqual(Notification.objects.count(), 1)

    def test_new_votes_and_both_direction_switches_notify_once(self):
        for user, first, second in (
            (self.bob, PostVote.UPVOTE, PostVote.DOWNVOTE),
            (self.carl, PostVote.DOWNVOTE, PostVote.UPVOTE),
        ):
            with self.subTest(first=first):
                _, action = PostVoteService.set_vote(user, self.post, first)
                self.assertEqual(action, "created")
                alerts = Notification.objects.filter(actor=user)
                initial = alerts.get()
                self.assertEqual(
                    initial.event_type, "upvote" if first == 1 else "downvote"
                )
                self.assertEqual(initial.recipient, self.alice)
                self.assertEqual(initial.target, self.post)
                _, action = PostVoteService.set_vote(user, self.post, second)
                self.assertEqual(action, "switched")
                self.assertCountEqual(
                    alerts.values_list("event_type", flat=True), ["upvote", "downvote"]
                )
                alerts.update(read=True)
                preserved = list(
                    alerts.order_by("pk").values("id", "timestamp", "read")
                )
                for value in (first, first, first, second, second, second):
                    PostVoteService.set_vote(user, self.post, value)
                PostVoteService.remove_vote(user, self.post)
                self.assertEqual(
                    list(alerts.order_by("pk").values("id", "timestamp", "read")),
                    preserved,
                )

    def test_unchanged_votes_and_metadata_saves_do_not_recreate_alerts(self):
        for user, value in (
            (self.bob, PostVote.UPVOTE),
            (self.carl, PostVote.DOWNVOTE),
        ):
            with self.subTest(value=value):
                vote, _ = PostVoteService.set_vote(user, self.post, value)
                Notification.objects.filter(actor=user).delete()
                vote.save()
                vote.save(update_fields=["value"])
                vote.value = -value
                vote.save(update_fields=["updated_at"])
                self.assertFalse(Notification.objects.exists())
                vote.refresh_from_db()
                self.assertEqual(vote.value, value)

    def test_downvote_api_notifies_post_or_reply_author_and_supports_reading(self):
        reply = PostService.reply(self.bob, self.post, body="A reply")
        Notification.objects.all().delete()
        for target, author, route, data in (
            (self.post, self.alice, "reactions:post-downvote", {}),
            (reply, self.bob, "reactions:post-set-vote", {"value": -1}),
        ):
            with self.subTest(route=route):
                self.authenticate(self.carl)
                url = reverse(route, args=[target.pk])
                self.assertEqual(
                    self.client.post(url, data, format="json").status_code, 201
                )
                self.authenticate(author)
                response = self.inbox()
                self.assertEqual(response.status_code, 200)
                alert = response.json()["data"][0]
                self.assertEqual(alert["event_type"], "downvote")
                self.assertEqual(alert["actor"]["id"], str(self.carl.pk))
                self.assertEqual(alert["subject"]["id"], target.pk)
                self.assertEqual(alert["subject"]["parent_id"], target.parent_id)
                count_url = reverse("notifications-unread-count")
                self.assertEqual(self.client.get(count_url).data, {"unread_count": 1})
                self.assertEqual(
                    self.client.post(
                        reverse("notifications-read", args=[alert["id"]])
                    ).status_code,
                    200,
                )
                self.authenticate(self.carl)
                self.client.post(url, data, format="json")
                self.client.post(url, data, format="json")
                self.authenticate(author)
                self.assertEqual(self.client.get(count_url).data, {"unread_count": 0})
                self.assertEqual(self.inbox().json()["data"][0]["id"], alert["id"])

    def test_reply_metadata_save_does_not_duplicate(self):
        reply = PostService.reply(self.bob, self.post, body="I agree")
        alert = Notification.objects.get()
        self.assertEqual(alert.recipient, self.alice)
        self.assertEqual(alert.event_type, Notification.Type.REPLY)
        self.assertEqual(alert.target, reply)
        reply.save(update_fields=["path", "root"])
        self.assertEqual(Notification.objects.count(), 1)

    def test_nested_reply_goes_to_immediate_parent_author(self):
        reply = PostService.reply(self.bob, self.post, body="I agree")
        Notification.objects.all().delete()
        nested = PostService.reply(self.carl, reply, body="Me too")
        alert = Notification.objects.get()
        self.assertEqual(alert.recipient, self.bob)
        self.assertEqual(alert.target, nested)

    def test_mentions_are_plain_text_on_creation_and_edit(self):
        post = PostService.create_post(
            self.bob,
            self.media,
            title="@alice",
            body="@alice @carl @bob nobody@email.test @missing",
        )
        PostService.update_post(self.bob, post, body="@alice edited @carl")
        self.assertFalse(Notification.objects.exists())

    def test_reply_with_mentions_notifies_only_the_parent_author(self):
        reply = PostService.reply(self.bob, self.post, body="@alice @carl hello")
        alert = Notification.objects.get()
        self.assertEqual(alert.recipient, self.alice)
        self.assertEqual(alert.event_type, Notification.Type.REPLY)
        self.assertEqual(alert.target, reply)

    def test_self_actions_do_not_notify(self):
        PostVoteService.upvote(self.alice, self.post)
        PostVoteService.downvote(self.alice, self.post)
        PostService.reply(self.alice, self.post, body="@alice hello")
        self.assertFalse(Notification.objects.exists())

    def test_blocked_interactions_do_not_notify_in_either_direction(self):
        for blocker, blocked in ((self.alice, self.bob), (self.bob, self.alice)):
            with self.subTest(blocker=blocker.username):
                Block.objects.all().delete()
                Block.objects.create(blocker=blocker, blocked=blocked)
                self.assertIsNone(self.upvote_notification())
                PostVoteService.upvote(self.bob, self.post)
                PostVoteService.downvote(self.bob, self.post)
                PostService.reply(self.bob, self.post, body="@alice hello")
                self.assertFalse(Notification.objects.exists())

    def test_deleted_post_is_not_a_notification_source(self):
        PostService.delete_post(self.alice, self.post)
        self.assertIsNone(self.upvote_notification())
        PostVoteService.downvote(self.bob, self.post)
        PostService.reply(self.bob, self.post, body="Reply to a removed post")
        self.assertFalse(Notification.objects.exists())

    def test_inactive_recipient_is_not_notified(self):
        self.alice.is_active = False
        self.alice.save(update_fields=["is_active"])
        self.assertIsNone(self.upvote_notification())
        PostVoteService.downvote(self.bob, self.post)

    def test_rolled_back_action_rolls_back_notification(self):
        with self.assertRaises(RuntimeError):
            with transaction.atomic():
                PostService.reply(self.bob, self.post, body="Hello")
                FollowService.follow_user(self.bob, self.alice)
                self.assertEqual(Notification.objects.count(), 2)
                raise RuntimeError("rollback")
        self.assertFalse(Notification.objects.exists())
        self.assertFalse(Follow.objects.exists())
        self.assertFalse(Post.objects.filter(parent=self.post).exists())

    def test_notification_uniqueness_is_enforced_in_database(self):
        alert = self.upvote_notification()
        with self.assertRaises(IntegrityError), transaction.atomic():
            Notification.objects.create(
                recipient=alert.recipient,
                actor=alert.actor,
                event_type=alert.event_type,
                content_type=alert.content_type,
                object_id=alert.object_id,
            )

    def test_raw_fixture_saves_do_not_trigger_notifications(self):
        follow = Follow(
            follower=self.bob, following=self.alice, created_at=timezone.now()
        )
        follow.save_base(raw=True)
        vote = PostVote(
            user=self.bob,
            post=self.post,
            value=PostVote.DOWNVOTE,
            created_at=timezone.now(),
            updated_at=timezone.now(),
        )
        vote.save_base(raw=True)
        self.assertFalse(Notification.objects.exists())


class DiscussionNotificationTests(NotificationTestCase):
    def test_root_changes_notify_each_replier_once(self):
        reply = PostService.reply(self.bob, self.post, body="First")
        PostService.reply(self.carl, reply, body="Nested")
        PostService.reply(self.bob, reply, body="Another")
        PostService.reply(self.alice, reply, body="Author reply")
        observer = User.objects.create_user(username="observer")
        FollowService.follow_user(observer, self.alice)
        PostVoteService.upvote(observer, self.post)
        Notification.objects.all().delete()

        PostService.update_post(self.alice, self.post, title="Revised")
        PostService.delete_post(self.alice, self.post)
        self.assertEqual(Notification.objects.count(), 4)
        for event in (Notification.Type.POST_UPDATED, Notification.Type.POST_DELETED):
            alerts = Notification.objects.filter(event_type=event)
            self.assertCountEqual(
                alerts.values_list("recipient_id", flat=True),
                [self.bob.pk, self.carl.pk],
            )
            self.assertEqual(
                set(alerts.values_list("actor_id", flat=True)), {self.alice.pk}
            )

    def test_reply_changes_notify_parent_and_descendants_but_not_siblings(self):
        parent = PostService.reply(self.bob, self.post, body="Parent")
        reply = PostService.reply(self.carl, parent, body="Changed node")
        descendant = User.objects.create_user(username="descendant")
        nested = PostService.reply(descendant, reply, body="Nested")
        PostService.reply(self.bob, nested, body="Parent also replied below")
        PostService.reply(self.alice, parent, body="Sibling")
        Notification.objects.all().delete()

        PostService.update_post(self.carl, reply, body="Edited")
        PostService.delete_post(self.carl, reply)
        self.assertEqual(Notification.objects.count(), 4)
        for event in (Notification.Type.POST_UPDATED, Notification.Type.POST_DELETED):
            self.assertCountEqual(
                Notification.objects.filter(event_type=event).values_list(
                    "recipient_id", flat=True
                ),
                [self.bob.pk, descendant.pk],
            )
        nested.refresh_from_db()
        self.assertFalse(nested.is_deleted)
        self.assertEqual(nested.body, "Nested")

    def test_separate_edits_are_distinct_and_replayed_action_keeps_read_state(self):
        reply = PostService.reply(self.bob, self.post, body="First")
        Notification.objects.all().delete()
        changed = PostService.update_post(self.bob, reply, body="Second")
        alert = Notification.objects.get()
        NotificationService.mark_read(self.alice, alert.pk)
        NotificationService.notify_post_changed(
            changed, Notification.Type.POST_UPDATED, activity_id=alert.activity_id
        )
        repeated = Notification.objects.get()
        self.assertEqual((repeated.pk, repeated.timestamp), (alert.pk, alert.timestamp))
        self.assertTrue(repeated.read)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Notification.objects.create(
                recipient=self.alice,
                actor=self.bob,
                event_type=alert.event_type,
                content_type=alert.content_type,
                object_id=alert.object_id,
                activity_id=alert.activity_id,
            )
        PostService.update_post(self.bob, reply, body="Third")
        self.assertEqual(Notification.objects.count(), 2)
        self.assertEqual(NotificationService.unread_count(self.alice), 1)
        self.assertEqual(
            Notification.objects.values("activity_id").distinct().count(), 2
        )

    def test_unchanged_content_metadata_and_repeated_delete_do_not_notify(self):
        PostService.reply(self.bob, self.post, body="Participant")
        Notification.objects.all().delete()
        events = Activity.objects.count()
        updated = PostService.update_post(
            self.alice, self.post, title="  The ending  ", body="My take"
        )
        updated.save(update_fields=["path", "root"])
        self.assertEqual(updated.updated_at, self.post.updated_at)
        self.assertEqual(Activity.objects.count(), events)
        self.assertFalse(Notification.objects.exists())
        deleted = PostService.delete_post(self.alice, self.post)
        PostService.delete_post(self.alice, self.post)
        self.assertEqual(Notification.objects.count(), 1)
        self.assertEqual(Activity.objects.count(), events + 1)
        self.post.refresh_from_db()
        self.assertEqual(self.post.updated_at, deleted.updated_at)

    def test_changes_exclude_blocked_and_inactive_participants(self):
        for blocker, blocked in ((self.alice, self.bob), (self.bob, self.alice)):
            with self.subTest(blocker=blocker.username):
                reply = PostService.reply(self.bob, self.post, body="Reply")
                PostService.reply(self.carl, reply, body="Nested")
                User.objects.filter(pk=self.carl.pk).update(is_active=False)
                block = Block.objects.create(blocker=blocker, blocked=blocked)
                Notification.objects.all().delete()
                PostService.update_post(self.bob, reply, body="Edited")
                PostService.delete_post(self.bob, reply)
                self.assertFalse(Notification.objects.exists())
                block.delete()

    def test_reply_lifecycle_api_keeps_notification_contract_and_hides_deleted_text(
        self,
    ):
        writer = APIClient()
        writer.credentials(
            HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(self.bob)}"
        )
        created = writer.post(
            reverse("posts:reply", args=[self.post.pk]),
            {"body": "Removed secret"},
            format="json",
        )
        self.assertEqual(created.status_code, 201)
        reply_id = created.json()["data"]["id"]
        updated = writer.patch(
            reverse("posts:update", args=[reply_id]),
            {"body": "Edited secret"},
            format="json",
        )
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(
            writer.delete(reverse("posts:delete", args=[reply_id])).status_code, 200
        )
        response = self.inbox()
        items = response.json()["data"]
        self.assertEqual(
            [item["event_type"] for item in items],
            ["post_deleted", "post_updated", "reply"],
        )
        self.assertEqual(response.json()["meta"]["pagination"]["count"], 3)
        self.assertEqual(
            self.client.get(reverse("notifications-unread-count")).json()["data"],
            {"unread_count": 3},
        )
        data = items[0]
        self.assertEqual(
            set(data), {"id", "event_type", "actor", "subject", "read", "timestamp"}
        )
        self.assertEqual(data["event_type"], "post_deleted")
        self.assertTrue(data["subject"]["is_deleted"])
        self.assertTrue(data["subject"]["available"])
        self.assertIsNone(data["subject"]["title"])
        self.assertIsNone(data["subject"]["excerpt"])
        self.assertEqual(data["subject"]["root_id"], self.post.pk)
        self.assertEqual(data["subject"]["media"]["tmdb_id"], 550)
        self.assertNotIn("Removed secret", response.content.decode())
        self.assertNotIn("Edited secret", response.content.decode())

    def test_changes_and_notifications_roll_back_together(self):
        reply = PostService.reply(self.bob, self.post, body="Original")
        Notification.objects.all().delete()
        events = Activity.objects.count()
        for operation in (
            lambda: PostService.update_post(self.bob, reply, body="Edited"),
            lambda: PostService.delete_post(self.bob, reply),
        ):
            with self.subTest(operation=operation):
                with self.assertRaises(RuntimeError), transaction.atomic():
                    operation()
                    self.assertEqual(Notification.objects.count(), 1)
                    raise RuntimeError("rollback")
                reply.refresh_from_db()
                self.assertEqual(reply.body, "Original")
                self.assertFalse(reply.is_deleted)
                self.assertEqual(Activity.objects.count(), events)
                self.assertFalse(Notification.objects.exists())

    def test_notification_failure_rolls_back_edits_and_deletions(self):
        reply = PostService.reply(self.bob, self.post, body="Original")
        Notification.objects.all().delete()
        events = Activity.objects.count()
        for operation in (
            lambda: PostService.update_post(self.bob, reply, body="Edited"),
            lambda: PostService.delete_post(self.bob, reply),
        ):
            with (
                self.subTest(operation=operation),
                patch.object(NotificationService, "notify", side_effect=RuntimeError),
            ):
                with self.assertRaises(RuntimeError):
                    operation()
                reply.refresh_from_db()
                self.assertEqual(reply.body, "Original")
                self.assertFalse(reply.is_deleted)
                self.assertEqual(Activity.objects.count(), events)
                self.assertFalse(Notification.objects.exists())


class NotificationPayloadTests(NotificationTestCase):
    def test_rich_post_subject_has_actor_and_media_without_links(self):
        self.bob.display_name = "Bob"
        self.bob.avatar_key = "bob/avatar.png"
        self.bob.save(update_fields=["display_name", "avatar_key"])
        alert = self.upvote_notification()
        with patch("apps.users.serializers.get_avatars_storage") as storage:
            storage.return_value.url.return_value = (
                "https://localhost/avatars/bob/avatar.png"
            )
            data = self.inbox().data["results"][0]
        self.assertEqual(data["id"], alert.pk)
        self.assertEqual(data["actor"]["username"], "bob")
        self.assertEqual(data["actor"]["display_name"], "Bob")
        self.assertEqual(
            data["actor"]["avatar"], "https://localhost/avatars/bob/avatar.png"
        )
        self.assertEqual(
            set(data["actor"]), {"id", "username", "display_name", "avatar"}
        )
        subject = data["subject"]
        self.assertEqual(subject["id"], self.post.pk)
        self.assertEqual(subject["root_id"], self.post.pk)
        self.assertIsNone(subject["parent_id"])
        self.assertEqual(subject["excerpt"], "My take")
        self.assertEqual(subject["media"]["tmdb_id"], 550)
        self.assertEqual(subject["media"]["title"], "Fight Club")
        self.assertNotIn("target_url", data)
        self.assertNotIn("content_type", data)
        self.assertNotIn("recipient", data)

    def test_follow_subject_is_current_profile_identity(self):
        Follow.objects.create(follower=self.bob, following=self.alice)
        self.bob.username = "renamed"
        self.bob.avatar = "https://example.test/avatar.png"
        self.bob.save(update_fields=["username", "avatar"])
        data = self.inbox().data["results"][0]
        self.assertEqual(data["actor"]["username"], "renamed")
        self.assertEqual(data["subject"]["profile"]["username"], "renamed")
        self.assertEqual(data["actor"]["avatar"], self.bob.avatar)

    def test_edited_content_is_current_and_excerpt_is_bounded(self):
        self.upvote_notification()
        self.assertEqual(
            self.inbox().data["results"][0]["subject"]["excerpt"], "My take"
        )
        PostService.update_post(self.alice, self.post, body="x" * 500)
        self.assertEqual(
            self.inbox().data["results"][0]["subject"]["excerpt"], "x" * 240
        )

    def test_soft_deleted_subject_has_no_text(self):
        self.upvote_notification()
        # Even if another writer forgot to clear text, serialization hides it.
        Post.objects.filter(pk=self.post.pk).update(
            is_deleted=True, body="secret", title="secret"
        )
        subject = self.inbox().data["results"][0]["subject"]
        self.assertTrue(subject["is_deleted"])
        self.assertIsNone(subject["title"])
        self.assertIsNone(subject["excerpt"])

    def test_removed_target_is_unavailable(self):
        alert = self.upvote_notification()
        self.post.delete()
        subject = self.inbox().data["results"][0]["subject"]
        self.assertEqual(
            subject, {"kind": "post", "id": alert.object_id, "available": False}
        )

    def test_blocking_after_notification_hides_it_immediately(self):
        self.upvote_notification()
        self.assertEqual(self.inbox().data["count"], 1)
        Block.objects.create(blocker=self.alice, blocked=self.bob)
        self.assertEqual(self.inbox().data["count"], 0)
        self.assertEqual(
            self.client.get(reverse("notifications-unread-count")).data["unread_count"],
            0,
        )

    def test_page_target_loading_is_batched_not_per_notification(self):
        alerts = []
        for i in range(20):
            post = PostService.create_post(self.alice, self.media, title=str(i))
            alerts.append(
                NotificationService.notify(
                    self.alice, self.bob, Notification.Type.UPVOTE, post
                )
            )
        # Pre-load actor/content type just like the inbox query does. The page
        # then requires one target query with a media JOIN for all twenty posts.
        rows = list(
            Notification.objects.filter(pk__in=[n.pk for n in alerts]).select_related(
                "actor", "content_type"
            )
        )
        with self.assertNumQueries(1):
            NotificationService.hydrate_subjects(rows)
            data = NotificationSerializer(rows, many=True).data
        self.assertEqual(len(data), 20)


class NotificationAPITests(NotificationTestCase):
    def test_empty_inbox_and_envelope(self):
        response = self.inbox()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["results"], [])
        self.assertEqual(response.data["count"], 0)
        self.assertEqual(response.json()["data"], [])
        self.assertEqual(response.json()["meta"]["pagination"]["count"], 0)
        self.assertEqual(response["Cache-Control"], "private, no-store")

    def test_pagination_and_order(self):
        for i in range(25):
            post = PostService.create_post(self.alice, self.media, title=str(i))
            NotificationService.notify(
                self.alice, self.bob, Notification.Type.UPVOTE, post
            )
        first = self.inbox()
        self.assertEqual(first.data["count"], 25)
        self.assertEqual(len(first.data["results"]), 20)
        second = self.client.get(reverse("notifications-list"), {"page": 2})
        self.assertEqual(len(second.data["results"]), 5)
        ids = [n["id"] for n in first.data["results"] + second.data["results"]]
        self.assertEqual(ids, sorted(ids, reverse=True))
        self.assertEqual(
            self.client.get(reverse("notifications-list"), {"page": 99}).status_code,
            404,
        )

    def test_list_cannot_be_redirected_to_another_recipient(self):
        NotificationService.notify(
            self.bob, self.carl, Notification.Type.FOLLOW, self.carl
        )
        self.assertEqual(
            self.client.get(
                reverse("notifications-list"), {"user": str(self.bob.pk)}
            ).data["count"],
            0,
        )
        self.assertEqual(
            self.client.get(reverse("get-notifications", args=["bob"])).status_code, 404
        )

    def test_mark_read_is_idempotent_and_count_is_current(self):
        alert = self.upvote_notification()
        count_url = reverse("notifications-unread-count")
        self.assertEqual(self.client.get(count_url).data["unread_count"], 1)
        for _ in range(2):
            response = self.client.post(
                reverse("notifications-read", args=[alert.pk]), {}, format="json"
            )
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.data, {"id": alert.pk, "read": True})
        alert.refresh_from_db()
        self.assertTrue(alert.read)
        self.assertEqual(self.client.get(count_url).data["unread_count"], 0)

    def test_mark_all_read_only_updates_caller(self):
        self.upvote_notification()
        other = NotificationService.notify(
            self.bob, self.carl, Notification.Type.FOLLOW, self.carl
        )
        url = reverse("notifications-read-all")
        self.assertEqual(self.client.post(url).data["updated"], 1)
        self.assertEqual(self.client.post(url).data["updated"], 0)
        other.refresh_from_db()
        self.assertFalse(other.read)

    def test_other_users_notification_ids_are_not_found(self):
        other = NotificationService.notify(
            self.bob, self.carl, Notification.Type.FOLLOW, self.carl
        )
        self.assertEqual(
            self.client.post(
                reverse("notifications-read", args=[other.pk])
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.post(
                reverse("toggle-read"), {"id": other.pk}, format="json"
            ).status_code,
            404,
        )
        other.refresh_from_db()
        self.assertFalse(other.read)

    def test_legacy_toggle_now_sets_read_instead_of_flipping(self):
        alert = self.upvote_notification()
        for _ in range(2):
            response = self.client.post(
                reverse("toggle-read"), {"id": alert.pk}, format="json"
            )
            self.assertEqual(response.status_code, 200)
            self.assertTrue(response.data["read"])
        for payload in ({}, {"id": "not-an-id"}, {"id": -1}):
            self.assertEqual(
                self.client.post(
                    reverse("toggle-read"), payload, format="json"
                ).status_code,
                400,
            )

    def test_all_endpoints_require_authentication(self):
        alert = self.upvote_notification()
        self.client.credentials()
        for method, url in (
            ("get", reverse("notifications-list")),
            ("get", reverse("notifications-unread-count")),
            ("post", reverse("notifications-read-all")),
            ("post", reverse("notifications-read", args=[alert.pk])),
        ):
            with self.subTest(url=url):
                self.assertEqual(getattr(self.client, method)(url).status_code, 401)

    def test_cookie_authenticated_write_enforces_csrf(self):
        alert = self.upvote_notification()
        browser = APIClient(enforce_csrf_checks=True)
        browser.cookies["access-token"] = str(AccessToken.for_user(self.alice))
        url = reverse("notifications-read", args=[alert.pk])
        self.assertEqual(browser.post(url).status_code, 403)
        browser.get(reverse("notifications-unread-count"))
        token = browser.cookies["csrftoken"].value
        self.assertEqual(browser.post(url, HTTP_X_CSRFTOKEN=token).status_code, 200)


class NotificationRetentionTests(NotificationTestCase):
    def test_cleanup_deletes_only_old_read_notifications(self):
        old_read = self.upvote_notification()
        old_unread = NotificationService.notify(
            self.alice, self.carl, Notification.Type.UPVOTE, self.post
        )
        recent = NotificationService.notify(
            self.alice, self.bob, Notification.Type.FOLLOW, self.bob
        )
        Notification.objects.filter(pk__in=[old_read.pk, old_unread.pk]).update(
            timestamp=timezone.now() - timedelta(days=91)
        )
        Notification.objects.filter(pk__in=[old_read.pk, recent.pk]).update(read=True)
        self.assertEqual(purge_read_notifications(), {"purged": 1})
        self.assertFalse(Notification.objects.filter(pk=old_read.pk).exists())
        self.assertTrue(Notification.objects.filter(pk=old_unread.pk).exists())
        self.assertTrue(Notification.objects.filter(pk=recent.pk).exists())
        self.assertEqual(purge_read_notifications(), {"purged": 0})

    @override_settings(NOTIFICATION_READ_RETENTION_DAYS=30)
    def test_cleanup_honors_retention_setting_and_batches(self):
        alert = self.upvote_notification()
        Notification.objects.filter(pk=alert.pk).update(
            read=True, timestamp=timezone.now() - timedelta(days=31)
        )
        with patch("apps.notifications.tasks.BATCH_SIZE", 1):
            self.assertEqual(purge_read_notifications()["purged"], 1)

    def test_nightly_job_is_registered(self):
        from django.conf import settings

        job = settings.CELERY_BEAT_SCHEDULE["purge-old-read-notifications"]
        self.assertEqual(
            job["task"], "apps.notifications.tasks.purge_read_notifications"
        )
        self.assertEqual(job["schedule"].hour, {3})


class NotificationSchemaTests(SimpleTestCase):
    def test_all_operations_document_envelopes_and_actual_inputs(self):
        from drf_spectacular.generators import SchemaGenerator
        from drf_spectacular.validation import validate_schema

        diagnostics = StringIO()
        with redirect_stderr(diagnostics):
            schema = SchemaGenerator(
                patterns=[
                    path("api/v1/notifications/", include("apps.notifications.urls"))
                ]
            ).get_schema(request=None, public=True)
        self.assertEqual(diagnostics.getvalue(), "")
        validate_schema(schema)
        paths = schema["paths"]
        self.assertEqual(len(paths), 6)
        for methods in paths.values():
            for operation in methods.values():
                self.assertTrue(operation["summary"])
                self.assertEqual(operation["tags"], ["Notifications"])
                self.assertNotIn({}, operation["security"])
                response = operation["responses"]["200"]["content"]["application/json"][
                    "schema"
                ]
                self.assertIn("$ref", response)
        components = schema["components"]["schemas"]
        for name in (
            "NotificationListResponse",
            "NotificationUnreadCountResponse",
            "NotificationReadResponse",
            "NotificationsReadAllResponse",
            "NotificationErrorResponse",
        ):
            self.assertEqual(
                set(components[name]["properties"]),
                {"success", "status_code", "message", "data", "errors", "meta"},
            )
        inbox = components["NotificationListResponse"]["properties"]
        self.assertEqual(inbox["data"]["type"], "array")
        self.assertEqual(
            inbox["data"]["items"], {"$ref": "#/components/schemas/Notification"}
        )
        self.assertEqual(
            inbox["meta"], {"$ref": "#/components/schemas/NotificationListMeta"}
        )
        pagination = components["NotificationPagination"]["properties"]
        self.assertEqual(set(pagination), {"count", "next", "previous"})
        self.assertTrue(pagination["next"]["nullable"])
        self.assertTrue(pagination["previous"]["nullable"])
        for route in (
            "/api/v1/notifications/{id}/read/",
            "/api/v1/notifications/read-all/",
        ):
            self.assertNotIn("requestBody", paths[route]["post"])
            self.assertIn("403", paths[route]["post"]["responses"])
        legacy = paths["/api/v1/notifications/toggle-read/"]["post"]
        self.assertTrue(legacy["deprecated"])
        self.assertTrue(legacy["requestBody"]["required"])
        self.assertEqual(components["NotificationReadRequest"]["required"], ["id"])
        self.assertEqual(
            components["NotificationReadRequest"]["properties"]["id"]["minimum"], 1
        )
        self.assertTrue(paths["/api/v1/notifications/{username}/"]["get"]["deprecated"])
        page = paths["/api/v1/notifications/"]["get"]["parameters"][0]
        self.assertEqual(page["name"], "page")
        self.assertIn({"type": "string", "enum": ["last"]}, page["schema"]["oneOf"])

    def test_contract_has_rich_subject_and_bodiless_read_operations(self):
        from drf_spectacular.generators import SchemaGenerator

        schema = SchemaGenerator(
            patterns=[
                path("api/v1/notifications/", include("apps.notifications.urls")),
            ]
        ).get_schema(request=None, public=True)
        paths = schema["paths"]
        self.assertIn("get", paths["/api/v1/notifications/"])
        self.assertIn("get", paths["/api/v1/notifications/unread-count/"])
        self.assertNotIn(
            "requestBody", paths["/api/v1/notifications/{id}/read/"]["post"]
        )
        components = schema["components"]["schemas"]
        properties = components["Notification"]["properties"]
        self.assertIn("actor", properties)
        self.assertIn("subject", properties)
        self.assertNotIn("target_url", properties)
        self.assertNotIn("activity_id", properties)
        event_schema = properties["event_type"]["allOf"][0]["$ref"].rsplit("/", 1)[-1]
        self.assertEqual(
            set(components[event_schema]["enum"]),
            {
                "follow",
                "upvote",
                "downvote",
                "reply",
                "post_updated",
                "post_deleted",
                "export_link_emailed",
            },
        )
        self.assertTrue(properties["actor"]["nullable"])
        self.assertEqual(len(components["NotificationSubject"]["oneOf"]), 4)
        export = components["NotificationExportSubject"]["properties"]
        self.assertEqual(
            set(export), {"kind", "id", "available", "status", "expires_at"}
        )
        self.assertEqual(export["id"]["format"], "uuid")
        self.assertEqual(
            components["NotificationPostSubject"]["properties"]["id"]["type"], "integer"
        )


class NotificationMigrationTests(TransactionTestCase):
    def test_discussion_migration_preserves_other_alerts_and_reverses(self):
        old = ("notifications", "0005_export_link_notifications")
        new = ("notifications", "0006_discussion_notifications")
        executor = MigrationExecutor(connection)
        latest = executor.loader.graph.leaf_nodes()
        executor.migrate([old])
        try:
            old_apps = executor.loader.project_state([old]).apps
            OldNotification = old_apps.get_model("notifications", "Notification")
            recipient = User.objects.create_user(username="migration-reader")
            actor = User.objects.create_user(username="migration-writer")
            media = Media.objects.create(tmdb_id=550, media_type="movie", title="Movie")
            post = Post.objects.create(
                author=actor, media=media, title="Post", path="1"
            )
            export = ExportRequest.objects.create(
                user=recipient, expires_at=timezone.now() + timedelta(hours=1)
            )
            for event, target in (
                ("follow", actor),
                ("like", post),
                ("reply", post),
                ("mention", post),
                ("export_link_emailed", export),
            ):
                OldNotification.objects.create(
                    recipient_id=recipient.pk,
                    actor_id=None if event == "export_link_emailed" else actor.pk,
                    event_type=event,
                    content_type_id=ContentType.objects.get_for_model(target).pk,
                    object_id=str(target.pk),
                    read=event == "follow",
                )
            OldNotification.objects.update(timestamp=timezone.now() - timedelta(days=2))
            preserved = list(
                OldNotification.objects.exclude(event_type="mention")
                .order_by("pk")
                .values()
            )
            MigrationExecutor(connection).migrate([new])
            self.assertEqual(
                list(Notification.objects.order_by("pk").values(*preserved[0])),
                preserved,
            )
            self.assertFalse(
                Notification.objects.filter(activity_id__isnull=False).exists()
            )
            for _ in range(2):
                activity = Activity.objects.create(
                    user=actor, event_type=EventType.POST_UPDATED
                )
                NotificationService.notify(
                    recipient,
                    actor,
                    Notification.Type.POST_UPDATED,
                    post,
                    activity_id=activity.pk,
                )
            self.assertEqual(Notification.objects.count(), 6)
            MigrationExecutor(connection).migrate([old])
            self.assertEqual(
                list(OldNotification.objects.order_by("pk").values()), preserved
            )
        finally:
            MigrationExecutor(connection).migrate(latest)

    def test_legacy_duplicates_normalize_before_unique_constraint(self):
        old = ("notifications", "0003_alter_notification_event_type")
        new = ("notifications", "0004_rich_notifications")
        executor = MigrationExecutor(connection)
        latest = executor.loader.graph.leaf_nodes()
        executor.migrate([old])
        try:
            previous_apps = executor.loader.project_state([old]).apps
            LegacyNotification = previous_apps.get_model(
                "notifications", "Notification"
            )
            recipient = User.objects.create_user(username="migration-recipient")
            actor = User.objects.create_user(username="migration-actor")
            target_type = ContentType.objects.get_for_model(User)
            values = {
                "recipient_id": recipient.pk,
                "actor_id": actor.pk,
                "event_type": "followed_user",
                "content_type_id": target_type.pk,
                "object_id": str(actor.pk),
            }
            oldest = LegacyNotification.objects.create(**values)
            newest = LegacyNotification.objects.create(**values)
            LegacyNotification.objects.filter(pk=oldest.pk).update(
                timestamp=timezone.now() - timedelta(days=1)
            )
            MigrationExecutor(connection).migrate([new])
            migrated_apps = (
                MigrationExecutor(connection).loader.project_state([new]).apps
            )
            MigratedNotification = migrated_apps.get_model(
                "notifications", "Notification"
            )
            self.assertEqual(MigratedNotification.objects.count(), 1)
            kept = MigratedNotification.objects.get()
            self.assertEqual(kept.pk, newest.pk)
            self.assertEqual(kept.event_type, Notification.Type.FOLLOW)
            with self.assertRaises(IntegrityError), transaction.atomic():
                MigratedNotification.objects.create(
                    **{**values, "event_type": Notification.Type.FOLLOW}
                )
        finally:
            MigrationExecutor(connection).migrate(latest)

    def test_vote_migration_preserves_rows_merges_duplicates_and_reverses(self):
        old = ("notifications", "0006_discussion_notifications")
        new = ("notifications", "0008_vote_notifications")
        executor = MigrationExecutor(connection)
        latest = executor.loader.graph.leaf_nodes()
        executor.migrate([old])
        try:
            OldNotification = executor.loader.project_state([old]).apps.get_model(
                "notifications", "Notification"
            )
            recipient = User.objects.create_user(username="vote-migration-reader")
            actor = User.objects.create_user(username="vote-migration-writer")
            media = Media.objects.create(tmdb_id=550, media_type="movie", title="Movie")
            posts = Post.objects.bulk_create(
                [
                    Post(author=recipient, media=media, title=str(i), path=str(i))
                    for i in range(4)
                ]
            )
            now = timezone.now()

            def alert(event, target, age, read=False):
                row = OldNotification.objects.create(
                    recipient_id=recipient.pk,
                    actor_id=actor.pk,
                    event_type=event,
                    content_type_id=ContentType.objects.get_for_model(target).pk,
                    object_id=str(target.pk),
                    read=read,
                )
                OldNotification.objects.filter(pk=row.pk).update(
                    timestamp=now - timedelta(days=age)
                )
                return row

            single = alert("like", posts[0], 4, read=True)
            older_like = alert("like", posts[1], 4)
            alert("upvote", posts[1], 2, read=True)
            older_upvote = alert("upvote", posts[2], 6)
            alert("like", posts[2], 1, read=True)
            unread = alert("like", posts[3], 3)
            alert("upvote", posts[3], 1)
            downvote = alert("downvote", posts[0], 0)
            follow = alert("follow", actor, 2, read=True)
            expected = list(
                OldNotification.objects.filter(
                    pk__in=[
                        single.pk,
                        older_like.pk,
                        older_upvote.pk,
                        unread.pk,
                        downvote.pk,
                        follow.pk,
                    ]
                )
                .order_by("pk")
                .values()
            )
            for row in expected:
                if row["event_type"] == "like":
                    row["event_type"] = "upvote"
                if row["id"] in (older_like.pk, older_upvote.pk):
                    row["read"] = True

            MigrationExecutor(connection).migrate([new])
            self.assertEqual(
                list(Notification.objects.order_by("pk").values()), expected
            )
            replayed = NotificationService.notify(
                recipient, actor, Notification.Type.UPVOTE, posts[0]
            )
            self.assertEqual(replayed.pk, single.pk)
            self.assertTrue(replayed.read)
            self.assertEqual(
                list(Notification.objects.order_by("pk").values()), expected
            )

            MigrationExecutor(connection).migrate([old])
            reversed_rows = [
                row
                | {
                    "event_type": "like"
                    if row["event_type"] == "upvote"
                    else row["event_type"]
                }
                for row in expected
                if row["event_type"] != "downvote"
            ]
            self.assertEqual(
                list(OldNotification.objects.order_by("pk").values()), reversed_rows
            )
        finally:
            MigrationExecutor(connection).migrate(latest)


class NotificationRefactorTests(TestCase):
    def setUp(self):
        self.recipient = User.objects.create_user(username="reader")
        self.actor = User.objects.create_user(username="actor")
        self.other = User.objects.create_user(username="other")
        self.media = Media.objects.create(
            tmdb_id=550, media_type="movie", title="Movie"
        )
        self.post = Post.objects.create(
            author=self.recipient,
            media=self.media,
            title="Post",
            body="Current text",
            path="1",
        )
        self.client = APIClient()
        self.client.force_authenticate(self.recipient)

    def alert(self):
        return NotificationService.notify(
            self.recipient, self.actor, Notification.Type.UPVOTE, self.post
        )

    def test_service_inbox_stays_lazy_and_recipient_scoped(self):
        alert = self.alert()
        NotificationService.notify(
            self.other, self.actor, Notification.Type.FOLLOW, self.actor
        )
        with self.assertNumQueries(0):
            inbox = NotificationService.inbox(self.recipient)
        self.assertEqual(list(inbox), [alert])

    def test_direct_read_operations_preserve_idempotence_and_counts(self):
        alert = self.alert()
        self.assertEqual(NotificationService.unread_count(self.recipient), 1)
        for _ in range(2):
            result = NotificationService.mark_read(self.recipient, alert.pk)
            self.assertEqual(result.pk, alert.pk)
            self.assertTrue(result.read)
        self.assertEqual(NotificationService.unread_count(self.recipient), 0)
        self.assertEqual(NotificationService.mark_all_read(self.recipient), 0)
        alert.refresh_from_db()
        self.assertTrue(alert.read)

    def test_direct_read_cannot_update_another_recipient(self):
        alert = self.alert()
        with self.assertRaises(Http404):
            NotificationService.mark_read(self.other, alert.pk)
        self.assertEqual(NotificationService.mark_all_read(self.other), 0)
        alert.refresh_from_db()
        self.assertFalse(alert.read)

    def test_both_block_directions_hide_notifications_from_reads_and_updates(self):
        alert = self.alert()
        for blocker, blocked in (
            (self.recipient, self.actor),
            (self.actor, self.recipient),
        ):
            with self.subTest(blocker=blocker.username):
                block = Block.objects.create(blocker=blocker, blocked=blocked)
                self.assertEqual(NotificationService.unread_count(self.recipient), 0)
                self.assertEqual(list(NotificationService.inbox(self.recipient)), [])
                for url, data in (
                    (reverse("notifications-read", args=[alert.pk]), {}),
                    (reverse("toggle-read"), {"id": alert.pk}),
                ):
                    self.assertEqual(
                        self.client.post(url, data, format="json").status_code, 404
                    )
                self.assertEqual(
                    self.client.post(reverse("notifications-read-all")).data,
                    {"updated": 0},
                )
                alert.refresh_from_db()
                self.assertFalse(alert.read)
                block.delete()
        self.assertEqual(NotificationService.unread_count(self.recipient), 1)

    def test_creation_maps_event_aliases(self):
        for alias, canonical, target in (
            ("followed_user", Notification.Type.FOLLOW, self.actor),
            ("upvoted_post", Notification.Type.UPVOTE, self.post),
            ("downvoted_post", Notification.Type.DOWNVOTE, self.post),
            ("post_created", Notification.Type.REPLY, self.post),
        ):
            with self.subTest(alias=alias):
                notification = NotificationService.notify(
                    self.recipient, self.actor, alias, target
                )
                self.assertEqual(notification.event_type, canonical)

    def test_unsupported_events_fail_without_creating_notifications(self):
        for event in ("unsupported", "mention", "like", "liked_post"):
            with (
                self.subTest(event=event),
                self.assertRaisesMessage(
                    ValueError, "Unsupported notification event type."
                ),
            ):
                NotificationService.notify(self.recipient, self.actor, event, self.post)
        self.assertFalse(Notification.objects.exists())

    def test_post_change_requires_action_identity_and_a_post_target(self):
        for event, target, activity_id in (
            (Notification.Type.POST_UPDATED, self.post, None),
            (Notification.Type.POST_DELETED, self.actor, 1),
            (Notification.Type.UPVOTE, self.post, 1),
            (Notification.Type.DOWNVOTE, self.post, 1),
        ):
            with self.subTest(event=event), self.assertRaises(ValueError):
                NotificationService.notify(
                    self.recipient, self.actor, event, target, activity_id=activity_id
                )
        self.assertIsNone(
            NotificationService.notify(
                self.recipient,
                self.actor,
                Notification.Type.POST_DELETED,
                self.post,
                activity_id=1,
            )
        )
        self.assertFalse(Notification.objects.exists())

    def test_notification_failure_rolls_back_the_reply(self):
        with patch.object(
            NotificationService,
            "notify",
            side_effect=RuntimeError("notification unavailable"),
        ):
            with self.assertRaisesMessage(RuntimeError, "notification unavailable"):
                PostService.reply(self.actor, self.post, body="Reply")
        self.assertEqual(Post.objects.count(), 1)
        self.assertFalse(Notification.objects.exists())

    def test_legacy_inbox_matches_the_canonical_response(self):
        self.alert()
        canonical = self.client.get(reverse("notifications-list"))
        legacy = self.client.get(
            reverse("get-notifications", args=[self.recipient.username])
        )
        self.assertEqual(legacy.status_code, 200)
        self.assertEqual(legacy.data, canonical.data)
        self.assertEqual(legacy["Cache-Control"], "private, no-store")
        self.assertEqual(
            self.client.get(
                reverse("get-notifications", args=[self.other.username])
            ).status_code,
            404,
        )

    def test_unread_count_has_the_existing_envelope_and_private_headers(self):
        self.alert()
        response = self.client.get(reverse("notifications-unread-count"))
        self.assertEqual(response.data, {"unread_count": 1})
        self.assertEqual(response.json()["data"], {"unread_count": 1})
        self.assertEqual(response["Cache-Control"], "private, no-store")

    def test_invalid_legacy_id_is_rejected_before_the_service(self):
        for payload in (
            {},
            {"id": "invalid"},
            {"id": 0},
            {"id": -1},
            {"id": 1.5},
            {"id": True},
        ):
            with (
                self.subTest(payload=payload),
                patch.object(NotificationService, "mark_read") as mark,
            ):
                response = self.client.post(
                    reverse("toggle-read"), payload, format="json"
                )
                self.assertEqual(response.status_code, 400)
                mark.assert_not_called()

    def test_bodyless_reads_do_not_require_a_payload_serializer(self):
        alert = self.alert()
        response = self.client.post(reverse("notifications-read", args=[alert.pk]))
        self.assertEqual(response.data, {"id": alert.pk, "read": True})
        self.assertEqual(
            self.client.post(reverse("notifications-read-all")).data, {"updated": 0}
        )

    def test_legacy_routes_require_authentication(self):
        self.client.force_authenticate(None)
        self.assertEqual(
            self.client.get(reverse("get-notifications", args=["reader"])).status_code,
            401,
        )
        self.assertEqual(
            self.client.post(
                reverse("toggle-read"), {"id": 1}, format="json"
            ).status_code,
            401,
        )

    def test_page_selection_happens_before_subject_hydration(self):
        content_type = ContentType.objects.get_for_model(Post)
        Notification.objects.bulk_create(
            [
                Notification(
                    recipient=self.recipient,
                    actor=self.actor,
                    event_type=Notification.Type.UPVOTE,
                    content_type=content_type,
                    object_id=str(number),
                )
                for number in range(1, 26)
            ]
        )
        with patch.object(
            NotificationService,
            "hydrate_subjects",
            wraps=NotificationService.hydrate_subjects,
        ) as hydrate:
            first = self.client.get(reverse("notifications-list"))
        self.assertEqual(first.status_code, 200)
        self.assertEqual(len(hydrate.call_args.args[0]), 20)
        self.assertEqual(first.data["count"], 25)
        last = self.client.get(reverse("notifications-list"), {"page": "last"})
        self.assertEqual(last.status_code, 200)
        self.assertEqual(len(last.data["results"]), 5)
        self.assertIsNone(last.data["next"])
        for page in (0, -1, "invalid", 99):
            with self.subTest(page=page):
                self.assertEqual(
                    self.client.get(
                        reverse("notifications-list"), {"page": page}
                    ).status_code,
                    404,
                )

    def test_malformed_and_unsupported_targets_do_not_break_the_inbox(self):
        for model, object_id in (
            (Post, "invalid"),
            (Post, ""),
            (Post, "-1"),
            (Post, "999999999999999999999999999999999999"),
            (User, "not-a-uuid"),
            (Media, "550_movie"),
        ):
            Notification.objects.create(
                recipient=self.recipient,
                actor=self.actor,
                event_type=Notification.Type.UPVOTE,
                content_type=ContentType.objects.get_for_model(model),
                object_id=object_id,
            )
        response = self.client.get(reverse("notifications-list"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 6)
        for notification in response.data["results"]:
            self.assertFalse(notification["subject"]["available"])

    def test_hydration_normalizes_valid_uuid_and_integer_target_ids(self):
        for target, object_id in (
            (self.actor, self.actor.pk.hex.upper()),
            (self.post, f"000{self.post.pk}"),
        ):
            Notification.objects.create(
                recipient=self.recipient,
                actor=self.actor,
                event_type=Notification.Type.FOLLOW,
                content_type=ContentType.objects.get_for_model(target),
                object_id=object_id,
            )
        response = self.client.get(reverse("notifications-list"))
        self.assertEqual(response.status_code, 200)
        for notification in response.data["results"]:
            self.assertTrue(notification["subject"]["available"])

    def test_mixed_subjects_are_loaded_in_two_queries(self):
        recipients = User.objects.bulk_create(
            [User(username=f"subject{number}") for number in range(10)]
        )
        posts = Post.objects.bulk_create(
            [
                Post(
                    author=self.recipient,
                    media=self.media,
                    title=str(number),
                    path=str(number),
                )
                for number in range(10)
            ]
        )
        for target in [*recipients, *posts]:
            NotificationService.notify(
                self.recipient, self.actor, Notification.Type.UPVOTE, target
            )
        rows = list(NotificationService.inbox(self.recipient))
        with self.assertNumQueries(2):
            hydrated = NotificationService.hydrate_subjects(rows)
            data = NotificationSerializer(hydrated, many=True).data
        self.assertEqual(len(data), 20)
        self.assertTrue(all(item["subject"]["available"] for item in data))

    def test_retention_honors_the_batch_limit(self):
        for number in range(3):
            post = Post.objects.create(
                author=self.recipient,
                media=self.media,
                title=str(number),
                path=str(number),
            )
            NotificationService.notify(
                self.recipient, self.actor, Notification.Type.UPVOTE, post
            )
        Notification.objects.update(
            read=True, timestamp=timezone.now() - timedelta(days=91)
        )
        self.assertEqual(
            NotificationService.purge_read(
                retention_days=90, batch_size=1, max_batches=1
            ),
            1,
        )
        self.assertEqual(Notification.objects.count(), 2)

    def test_retention_preserves_notifications_exactly_at_the_cutoff(self):
        alert = self.alert()
        now = timezone.now()
        Notification.objects.filter(pk=alert.pk).update(
            read=True, timestamp=now - timedelta(days=90)
        )
        with patch("apps.notifications.services.timezone.now", return_value=now):
            self.assertEqual(NotificationService.purge_read(retention_days=90), 0)
        self.assertTrue(Notification.objects.filter(pk=alert.pk).exists())

    @override_settings(NOTIFICATION_READ_RETENTION_DAYS=30)
    def test_retention_task_delegates_to_the_service(self):
        with patch.object(NotificationService, "purge_read", return_value=3) as purge:
            self.assertEqual(purge_read_notifications(), {"purged": 3})
        purge.assert_called_once_with(
            retention_days=30, batch_size=1000, max_batches=10
        )

    def test_unexpected_service_failures_use_the_central_safe_handler(self):
        alert = self.alert()
        for method, url, data, service in (
            ("get", reverse("notifications-list"), {}, "inbox"),
            ("get", reverse("get-notifications", args=["reader"]), {}, "inbox"),
            ("get", reverse("notifications-unread-count"), {}, "unread_count"),
            ("post", reverse("notifications-read", args=[alert.pk]), {}, "mark_read"),
            ("post", reverse("toggle-read"), {"id": alert.pk}, "mark_read"),
            ("post", reverse("notifications-read-all"), {}, "mark_all_read"),
        ):
            with (
                self.subTest(url=url),
                patch.object(
                    NotificationService,
                    service,
                    side_effect=RuntimeError("internal-notification-detail"),
                ),
                patch("core.exceptions.logger") as logger,
            ):
                response = getattr(self.client, method)(url, data)
                self.assertEqual(response.status_code, 500)
                self.assertNotIn(
                    "internal-notification-detail", response.content.decode()
                )
                logger.exception.assert_called_once()

    def test_failed_read_update_does_not_mark_the_notification_read(self):
        alert = self.alert()
        with (
            patch(
                "django.db.models.query.QuerySet.update",
                side_effect=RuntimeError("write unavailable"),
            ),
            patch("core.exceptions.logger") as logger,
        ):
            response = self.client.post(reverse("notifications-read", args=[alert.pk]))
        self.assertEqual(response.status_code, 500)
        logger.exception.assert_called_once()
        alert.refresh_from_db()
        self.assertFalse(alert.read)


class NotificationConcurrencyTests(TransactionTestCase):
    def setUp(self):
        self.recipient = User.objects.create_user(username="reader")
        self.actor = User.objects.create_user(username="actor")
        self.other = User.objects.create_user(username="other")
        self.media = Media.objects.create(
            tmdb_id=550, media_type="movie", title="Movie"
        )
        self.post = Post.objects.create(
            author=self.recipient, media=self.media, title="Post", path="1"
        )
        ContentType.objects.get_for_model(Post)

    def run_concurrently(self, operation):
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
    def test_concurrent_export_email_notifications_are_deduplicated(self):
        export = ExportRequest.objects.create(
            user=self.recipient, expires_at=timezone.now() + timedelta(hours=1)
        )
        ContentType.objects.get_for_model(ExportRequest)
        results = self.run_concurrently(
            lambda: (
                NotificationService.notify_export_link_emailed(
                    self.recipient.pk, export.pk
                ).pk
            )
        )
        self.assertEqual(results[0], results[1])
        self.assertEqual(Notification.objects.count(), 1)

    @skipUnlessDBFeature("has_select_for_update")
    def test_concurrent_notification_creation_is_deduplicated(self):
        for event in (Notification.Type.UPVOTE, Notification.Type.DOWNVOTE):
            with self.subTest(event=event):
                results = self.run_concurrently(
                    lambda: (
                        NotificationService.notify(
                            self.recipient, self.actor, event, self.post
                        ).pk
                    )
                )
                self.assertEqual(results[0], results[1])
                self.assertEqual(
                    Notification.objects.filter(event_type=event).count(), 1
                )
        self.assertEqual(Notification.objects.count(), 2)

    @skipUnlessDBFeature("has_select_for_update")
    def test_concurrent_action_notifications_are_deduplicated(self):
        activity = Activity.objects.create(
            user=self.actor, event_type=EventType.POST_UPDATED
        )
        results = self.run_concurrently(
            lambda: (
                NotificationService.notify(
                    self.recipient,
                    self.actor,
                    Notification.Type.POST_UPDATED,
                    self.post,
                    activity_id=activity.pk,
                ).pk
            )
        )
        self.assertEqual(results[0], results[1])
        self.assertEqual(Notification.objects.count(), 1)

    @skipUnlessDBFeature("has_select_for_update")
    def test_concurrent_identical_post_changes_create_one_action(self):
        reply = PostService.reply(self.actor, self.post, body="Original")
        Notification.objects.all().delete()
        for event, operation in (
            (
                EventType.POST_UPDATED,
                lambda: PostService.update_post(self.actor, reply, body="Edited"),
            ),
            (
                EventType.POST_DELETED,
                lambda: PostService.delete_post(self.actor, reply),
            ),
        ):
            with self.subTest(event=event):
                self.run_concurrently(operation)
                self.assertEqual(Activity.objects.filter(event_type=event).count(), 1)
                self.assertEqual(
                    Notification.objects.filter(event_type=event).count(), 1
                )

    @skipUnlessDBFeature("has_select_for_update")
    def test_concurrent_read_requests_are_idempotent(self):
        alert = NotificationService.notify(
            self.recipient, self.actor, Notification.Type.UPVOTE, self.post
        )
        results = self.run_concurrently(
            lambda: NotificationService.mark_read(self.recipient, alert.pk).read
        )
        self.assertEqual(results, [True, True])
        self.assertEqual(NotificationService.unread_count(self.recipient), 0)

    @skipUnlessDBFeature("has_select_for_update")
    def test_concurrent_read_all_counts_only_actual_visible_updates(self):
        for number in range(3):
            post = Post.objects.create(
                author=self.recipient,
                media=self.media,
                title=str(number),
                path=str(number),
            )
            NotificationService.notify(
                self.recipient, self.actor, Notification.Type.UPVOTE, post
            )
        hidden = NotificationService.notify(
            self.recipient, self.other, Notification.Type.FOLLOW, self.other
        )
        someone_elses = NotificationService.notify(
            self.other, self.actor, Notification.Type.FOLLOW, self.actor
        )
        Block.objects.create(blocker=self.recipient, blocked=self.other)
        results = self.run_concurrently(
            lambda: NotificationService.mark_all_read(self.recipient)
        )
        self.assertCountEqual(results, [3, 0])
        self.assertEqual(NotificationService.unread_count(self.recipient), 0)
        hidden.refresh_from_db()
        someone_elses.refresh_from_db()
        self.assertFalse(hidden.read)
        self.assertFalse(someone_elses.read)


class ExportEmailNotificationTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="export-owner")
        self.other = User.objects.create_user(username="other-export-owner")
        self.export = ExportRequest.objects.create(
            user=self.user,
            status=ExportRequest.Status.READY,
            storage_key="private/archive.json.gz",
            expires_at=timezone.now() + timedelta(hours=1),
        )
        self.client = APIClient()
        self.client.force_authenticate(self.user)

    def notify(self):
        return NotificationService.notify_export_link_emailed(
            self.user.pk, self.export.pk
        )

    def test_system_notification_has_no_actor_and_a_private_export_subject(self):
        notification = self.notify()
        self.assertIsNone(notification.actor_id)
        self.assertEqual(notification.event_type, Notification.Type.EXPORT_LINK_EMAILED)
        self.assertEqual(notification.target, self.export)
        self.assertIn("System", str(notification))
        response = self.client.get(reverse("notifications-list"))
        self.assertEqual(response.status_code, 200)
        data = response.data["results"][0]
        self.assertIsNone(data["actor"])
        self.assertEqual(
            data["subject"],
            {
                "kind": "export",
                "id": str(self.export.pk),
                "available": True,
                "status": "ready",
                "expires_at": self.export.expires_at.isoformat(),
            },
        )
        self.assertNotIn(self.export.storage_key, response.content.decode())
        for field in ("url", "storage_key", "email", "error"):
            self.assertNotIn(field, data["subject"])

    def test_repeated_creation_keeps_one_notification_and_preserves_read_state(self):
        notification = self.notify()
        NotificationService.mark_read(self.user, notification.pk)
        repeated = NotificationService.notify_export_link_emailed(
            str(self.user.pk), self.export.pk.hex.upper()
        )
        self.assertEqual(repeated.pk, notification.pk)
        self.assertEqual(repeated.timestamp, notification.timestamp)
        self.assertTrue(repeated.read)
        self.assertEqual(Notification.objects.count(), 1)
        self.assertEqual(NotificationService.unread_count(self.user), 0)

    def test_database_constraint_deduplicates_null_actors(self):
        notification = self.notify()
        with self.assertRaises(IntegrityError), transaction.atomic():
            Notification.objects.create(
                recipient=self.user,
                actor=None,
                event_type=notification.event_type,
                content_type=notification.content_type,
                object_id=notification.object_id,
            )

    def test_social_notification_path_cannot_create_a_system_event(self):
        with self.assertRaises(ValueError):
            NotificationService.notify(
                self.user,
                self.other,
                Notification.Type.EXPORT_LINK_EMAILED,
                self.export,
            )
        self.assertFalse(Notification.objects.exists())

    def test_wrong_export_owner_is_not_notified(self):
        self.assertIsNone(
            NotificationService.notify_export_link_emailed(
                self.other.pk, self.export.pk
            )
        )
        self.assertFalse(Notification.objects.exists())

    def test_deleted_and_inactive_recipients_are_skipped(self):
        self.user.is_active = False
        self.user.save(update_fields=["is_active"])
        self.assertIsNone(self.notify())
        user_id = self.user.pk
        self.user.delete()
        self.assertIsNone(
            NotificationService.notify_export_link_emailed(user_id, self.export.pk)
        )
        self.assertFalse(Notification.objects.exists())

    def test_notification_can_arrive_after_export_revocation(self):
        export_id = self.export.pk
        self.export.delete()
        notification = NotificationService.notify_export_link_emailed(
            self.user.pk, export_id
        )
        self.assertEqual(
            NotificationSerializer(notification).data["subject"],
            {"kind": "export", "id": str(export_id), "available": False},
        )

    def test_revoked_export_keeps_a_safe_unavailable_notification(self):
        self.notify()
        export_id = self.export.pk
        self.export.delete()
        response = self.client.get(reverse("notifications-list"))
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(
            response.data["results"][0]["subject"],
            {"kind": "export", "id": str(export_id), "available": False},
        )

    def test_expired_or_failed_exports_are_not_available(self):
        self.notify()
        for changes in (
            {"expires_at": timezone.now() - timedelta(seconds=1)},
            {"expires_at": timezone.now() + timedelta(hours=1), "status": "failed"},
        ):
            with self.subTest(changes=changes):
                ExportRequest.objects.filter(pk=self.export.pk).update(**changes)
                response = self.client.get(reverse("notifications-list"))
                self.assertFalse(response.data["results"][0]["subject"]["available"])

    def test_foreign_export_metadata_is_hidden_in_both_serialization_paths(self):
        notification = self.notify()
        ExportRequest.objects.filter(pk=self.export.pk).update(user=self.other)
        for hydrated in (False, True):
            with self.subTest(hydrated=hydrated):
                notification = Notification.objects.get(pk=notification.pk)
                if hydrated:
                    NotificationService.hydrate_subjects([notification])
                self.assertEqual(
                    NotificationSerializer(notification).data["subject"],
                    {"kind": "export", "id": str(self.export.pk), "available": False},
                )

    def test_malformed_export_ids_are_unavailable_without_breaking_the_inbox(self):
        notification = self.notify()
        Notification.objects.filter(pk=notification.pk).update(object_id="not-a-uuid")
        response = self.client.get(reverse("notifications-list"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.data["results"][0]["subject"],
            {"kind": "export", "id": "not-a-uuid", "available": False},
        )

    def test_system_notifications_survive_social_block_filters(self):
        notification = self.notify()
        for blocker, blocked in ((self.user, self.other), (self.other, self.user)):
            with self.subTest(blocker=blocker.pk):
                block = Block.objects.create(blocker=blocker, blocked=blocked)
                self.assertEqual(NotificationService.unread_count(self.user), 1)
                self.assertEqual(
                    list(NotificationService.inbox(self.user)), [notification]
                )
                block.delete()

    def test_only_the_recipient_can_read_or_mark_the_notification(self):
        notification = self.notify()
        self.client.force_authenticate(self.other)
        self.assertEqual(
            self.client.get(reverse("notifications-list")).data["count"], 0
        )
        self.assertEqual(
            self.client.post(
                reverse("notifications-read", args=[notification.pk])
            ).status_code,
            404,
        )
        self.assertEqual(NotificationService.mark_all_read(self.other), 0)
        self.client.force_authenticate(self.user)
        self.assertEqual(
            self.client.get(reverse("notifications-unread-count")).data["unread_count"],
            1,
        )
        self.assertEqual(
            self.client.post(
                reverse("notifications-read", args=[notification.pk])
            ).status_code,
            200,
        )
        self.assertEqual(NotificationService.unread_count(self.user), 0)

    def test_export_subjects_are_batch_loaded_in_one_query(self):
        for _ in range(10):
            export = ExportRequest.objects.create(
                user=self.user,
                status="ready",
                expires_at=timezone.now() + timedelta(hours=1),
            )
            NotificationService.notify_export_link_emailed(self.user.pk, export.pk)
        notifications = list(NotificationService.inbox(self.user))
        with self.assertNumQueries(1):
            NotificationService.hydrate_subjects(notifications)
            data = NotificationSerializer(notifications, many=True).data
        self.assertEqual(len(data), 10)
        self.assertTrue(all(item["subject"]["available"] for item in data))

    def test_collector_and_retention_support_system_notifications(self):
        notification = self.notify()
        exported = ExportCollectorService.collect(self.user)["notifications"]
        self.assertEqual(len(exported), 1)
        self.assertIsNone(exported[0]["from_user"])
        self.assertEqual(exported[0]["type"], "export_link_emailed")
        Notification.objects.filter(pk=notification.pk).update(
            read=True, timestamp=timezone.now() - timedelta(days=91)
        )
        self.assertEqual(NotificationService.purge_read(retention_days=90), 1)

    def test_notification_task_never_sends_email(self):
        with patch("apps.gdpr.services.exports.send_mail") as send:
            self.assertEqual(
                notify_export_link_emailed(str(self.user.pk), str(self.export.pk)),
                {"status": "notified"},
            )
            self.assertEqual(
                notify_export_link_emailed(str(self.user.pk), str(self.export.pk)),
                {"status": "notified"},
            )
        send.assert_not_called()
        self.assertEqual(Notification.objects.count(), 1)


class ExportEmailNotificationMigrationTests(TransactionTestCase):
    def test_system_notification_migration_preserves_social_notifications(self):
        executor = MigrationExecutor(connection)
        latest = executor.loader.graph.leaf_nodes()
        executor.migrate([("notifications", "0004_rich_notifications")])
        try:
            old_apps = executor.loader.project_state(
                [("notifications", "0004_rich_notifications")]
            ).apps
            OldNotification = old_apps.get_model("notifications", "Notification")
            owner = User.objects.create_user(username="migration-export-owner")
            actor = User.objects.create_user(username="migration-export-actor")
            notification = OldNotification.objects.create(
                recipient_id=owner.pk,
                actor_id=actor.pk,
                event_type="follow",
                content_type_id=ContentType.objects.get_for_model(User).pk,
                object_id=str(actor.pk),
            )
            MigrationExecutor(connection).migrate(latest)
            notification = Notification.objects.get(pk=notification.pk)
            self.assertEqual(notification.actor_id, actor.pk)
            export = ExportRequest.objects.create(
                user=owner, expires_at=timezone.now() + timedelta(hours=1)
            )
            system = NotificationService.notify_export_link_emailed(owner.pk, export.pk)
            self.assertIsNone(system.actor_id)
            with self.assertRaises(IntegrityError), transaction.atomic():
                Notification.objects.create(
                    recipient=owner,
                    actor=None,
                    event_type=system.event_type,
                    content_type=system.content_type,
                    object_id=system.object_id,
                )
        finally:
            MigrationExecutor(connection).migrate(latest)
