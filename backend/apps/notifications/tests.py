from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.contenttypes.models import ContentType
from django.db import IntegrityError, connection, transaction
from django.db.migrations.executor import MigrationExecutor
from django.test import SimpleTestCase, TestCase, TransactionTestCase, override_settings
from django.urls import include, path, reverse
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from apps.media.models import Media
from apps.notifications.models import Notification
from apps.notifications.serializers import NotificationSerializer
from apps.notifications.services import hydrate_subjects, notify
from apps.notifications.tasks import purge_read_notifications
from apps.posts.models import Post
from apps.posts.services import PostService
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

    def like_notification(self):
        return notify(self.alice, self.bob, Notification.Type.LIKE, self.post)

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

    def test_new_upvote_and_downvote_switch(self):
        PostVoteService.downvote(self.bob, self.post)
        self.assertFalse(Notification.objects.exists())
        PostVoteService.upvote(self.bob, self.post)
        alert = Notification.objects.get()
        self.assertEqual(alert.event_type, Notification.Type.LIKE)
        self.assertEqual(alert.target, self.post)
        PostVoteService.upvote(self.bob, self.post)  # toggle off
        PostVoteService.upvote(self.bob, self.post)  # on again, same logical alert
        self.assertEqual(Notification.objects.count(), 1)

    def test_vote_metadata_save_is_not_another_like(self):
        vote, _ = PostVoteService.upvote(self.bob, self.post)
        vote.save(update_fields=["updated_at"])
        self.assertEqual(Notification.objects.count(), 1)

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

    def test_mentions_in_title_and_body_are_deduplicated(self):
        post = PostService.create_post(
            self.bob,
            self.media,
            title="@alice",
            body="@alice @carl @bob nobody@email.test @missing",
        )
        alerts = Notification.objects.filter(object_id=str(post.pk))
        self.assertEqual(
            set(alerts.values_list("recipient__username", flat=True)), {"alice", "carl"}
        )
        self.assertEqual(alerts.count(), 2)
        self.assertEqual(
            set(alerts.values_list("event_type", flat=True)),
            {Notification.Type.MENTION},
        )

    def test_reply_mention_of_recipient_is_one_notification(self):
        reply = PostService.reply(self.bob, self.post, body="@alice @carl hello")
        alerts = Notification.objects.filter(object_id=str(reply.pk))
        self.assertEqual(
            alerts.get(recipient=self.alice).event_type, Notification.Type.REPLY
        )
        self.assertEqual(
            alerts.get(recipient=self.carl).event_type, Notification.Type.MENTION
        )
        self.assertEqual(alerts.count(), 2)

    def test_edit_notifies_only_new_mentions(self):
        post = PostService.create_post(
            self.bob, self.media, title="A take", body="@alice hello"
        )
        PostService.update_post(self.bob, post, body="@alice @carl hello")
        self.assertEqual(Notification.objects.count(), 2)
        PostService.update_post(self.bob, post, body="@alice @carl revised")
        self.assertEqual(Notification.objects.count(), 2)

    def test_edit_mention_does_not_duplicate_existing_reply_alert(self):
        reply = PostService.reply(self.bob, self.post, body="Hello")
        PostService.update_post(self.bob, reply, body="@alice hello")
        self.assertEqual(Notification.objects.count(), 1)

    def test_self_actions_do_not_notify(self):
        PostVoteService.upvote(self.alice, self.post)
        PostService.reply(self.alice, self.post, body="@alice hello")
        self.assertFalse(Notification.objects.exists())

    def test_blocked_interactions_do_not_notify_in_either_direction(self):
        for blocker, blocked in ((self.alice, self.bob), (self.bob, self.alice)):
            with self.subTest(blocker=blocker.username):
                Block.objects.all().delete()
                Block.objects.create(blocker=blocker, blocked=blocked)
                self.assertIsNone(self.like_notification())
                PostService.reply(self.bob, self.post, body="@alice hello")
                self.assertFalse(Notification.objects.exists())

    def test_deleted_post_is_not_a_notification_source(self):
        PostService.delete_post(self.alice, self.post)
        self.assertIsNone(self.like_notification())
        PostService.reply(self.bob, self.post, body="Reply to a removed post")
        self.assertFalse(Notification.objects.exists())

    def test_inactive_recipient_is_not_notified(self):
        self.alice.is_active = False
        self.alice.save(update_fields=["is_active"])
        self.assertIsNone(self.like_notification())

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
        alert = self.like_notification()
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
        self.assertFalse(Notification.objects.exists())


class NotificationPayloadTests(NotificationTestCase):
    def test_rich_post_subject_has_actor_and_media_without_links(self):
        self.bob.display_name = "Bob"
        self.bob.avatar_key = "bob/avatar.png"
        self.bob.save(update_fields=["display_name", "avatar_key"])
        alert = self.like_notification()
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
        self.like_notification()
        self.assertEqual(
            self.inbox().data["results"][0]["subject"]["excerpt"], "My take"
        )
        PostService.update_post(self.alice, self.post, body="x" * 500)
        self.assertEqual(
            self.inbox().data["results"][0]["subject"]["excerpt"], "x" * 240
        )

    def test_soft_deleted_subject_has_no_text(self):
        self.like_notification()
        # Even if another writer forgot to clear text, serialization hides it.
        Post.objects.filter(pk=self.post.pk).update(
            is_deleted=True, body="secret", title="secret"
        )
        subject = self.inbox().data["results"][0]["subject"]
        self.assertTrue(subject["is_deleted"])
        self.assertIsNone(subject["title"])
        self.assertIsNone(subject["excerpt"])

    def test_removed_target_is_unavailable(self):
        alert = self.like_notification()
        self.post.delete()
        subject = self.inbox().data["results"][0]["subject"]
        self.assertEqual(
            subject, {"kind": "post", "id": alert.object_id, "available": False}
        )

    def test_blocking_after_notification_hides_it_immediately(self):
        self.like_notification()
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
            alerts.append(notify(self.alice, self.bob, Notification.Type.LIKE, post))
        # Pre-load actor/content type just like the inbox query does. The page
        # then requires one target query with a media JOIN for all twenty posts.
        rows = list(
            Notification.objects.filter(pk__in=[n.pk for n in alerts]).select_related(
                "actor", "content_type"
            )
        )
        with self.assertNumQueries(1):
            hydrate_subjects(rows)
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
            notify(self.alice, self.bob, Notification.Type.LIKE, post)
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
        notify(self.bob, self.carl, Notification.Type.FOLLOW, self.carl)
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
        alert = self.like_notification()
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
        self.like_notification()
        other = notify(self.bob, self.carl, Notification.Type.FOLLOW, self.carl)
        url = reverse("notifications-read-all")
        self.assertEqual(self.client.post(url).data["updated"], 1)
        self.assertEqual(self.client.post(url).data["updated"], 0)
        other.refresh_from_db()
        self.assertFalse(other.read)

    def test_other_users_notification_ids_are_not_found(self):
        other = notify(self.bob, self.carl, Notification.Type.FOLLOW, self.carl)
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
        alert = self.like_notification()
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
        alert = self.like_notification()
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
        alert = self.like_notification()
        browser = APIClient(enforce_csrf_checks=True)
        browser.cookies["access-token"] = str(AccessToken.for_user(self.alice))
        url = reverse("notifications-read", args=[alert.pk])
        self.assertEqual(browser.post(url).status_code, 403)
        browser.get(reverse("notifications-unread-count"))
        token = browser.cookies["csrftoken"].value
        self.assertEqual(browser.post(url, HTTP_X_CSRFTOKEN=token).status_code, 200)


class NotificationRetentionTests(NotificationTestCase):
    def test_cleanup_deletes_only_old_read_notifications(self):
        old_read = self.like_notification()
        old_unread = notify(self.alice, self.carl, Notification.Type.LIKE, self.post)
        recent = notify(self.alice, self.bob, Notification.Type.FOLLOW, self.bob)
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
        alert = self.like_notification()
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
        self.assertEqual(len(components["NotificationSubject"]["oneOf"]), 3)
        self.assertEqual(
            components["NotificationPostSubject"]["properties"]["id"]["type"], "integer"
        )


class NotificationMigrationTests(TransactionTestCase):
    def test_legacy_duplicates_normalize_before_unique_constraint(self):
        old = ("notifications", "0003_alter_notification_event_type")
        new = ("notifications", "0004_rich_notifications")
        executor = MigrationExecutor(connection)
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
            self.assertEqual(Notification.objects.count(), 1)
            kept = Notification.objects.get()
            self.assertEqual(kept.pk, newest.pk)
            self.assertEqual(kept.event_type, Notification.Type.FOLLOW)
            with self.assertRaises(IntegrityError), transaction.atomic():
                Notification.objects.create(
                    **{**values, "event_type": Notification.Type.FOLLOW}
                )
        finally:
            MigrationExecutor(connection).migrate([new])
