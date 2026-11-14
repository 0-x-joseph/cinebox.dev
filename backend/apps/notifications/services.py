from collections import defaultdict
from datetime import timedelta
from uuid import UUID

from django.contrib.auth import get_user_model
from django.contrib.contenttypes.models import ContentType
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.exceptions import NotFound

from apps.gdpr.models import ExportRequest
from apps.notifications.models import Notification
from apps.posts.models import Post
from apps.reactions.models import PostVote
from apps.social.models import Block

User = get_user_model()
MAX_POST_ID = 2**63 - 1


class NotificationService:
    @classmethod
    def notify(cls, recipient, actor, event_type, target, *, activity_id=None):
        aliases = {
            "followed_user": Notification.Type.FOLLOW,
            "upvoted_post": Notification.Type.UPVOTE,
            "downvoted_post": Notification.Type.DOWNVOTE,
            "post_created": Notification.Type.REPLY,
        }
        event_type = aliases.get(event_type, event_type)
        if (
            event_type not in Notification.Type.values
            or event_type == Notification.Type.EXPORT_LINK_EMAILED
        ):
            raise ValueError("Unsupported notification event type.")
        post_change = event_type in (
            Notification.Type.POST_UPDATED,
            Notification.Type.POST_DELETED,
        )
        if post_change and (not isinstance(target, Post) or activity_id is None):
            raise ValueError("Post changes require a post and an activity ID.")
        if not post_change and activity_id is not None:
            raise ValueError("Only post changes accept an activity ID.")
        if actor.pk == recipient.pk or not recipient.is_active:
            return None
        if Block.objects.filter(
            Q(blocker=actor, blocked=recipient) | Q(blocker=recipient, blocked=actor)
        ).exists():
            return None
        if (
            isinstance(target, Post)
            and not Post.objects.filter(
                pk=target.pk, is_deleted=event_type == Notification.Type.POST_DELETED
            ).exists()
        ):
            return None

        notification, _ = Notification.objects.get_or_create(
            recipient=recipient,
            actor=actor,
            event_type=event_type,
            content_type=ContentType.objects.get_for_model(target),
            object_id=str(target.pk),
            activity_id=activity_id,
        )
        return notification

    @classmethod
    def notify_export_link_emailed(cls, recipient_id, export_id):
        recipient = User.objects.filter(pk=recipient_id, is_active=True).first()
        if recipient is None:
            return None
        export_id = str(UUID(str(export_id)))
        owner_id = (
            ExportRequest.objects.filter(pk=export_id)
            .values_list("user_id", flat=True)
            .first()
        )
        if owner_id is not None and owner_id != recipient.pk:
            return None
        notification, _ = Notification.objects.get_or_create(
            recipient=recipient,
            actor=None,
            event_type=Notification.Type.EXPORT_LINK_EMAILED,
            content_type=ContentType.objects.get_for_model(ExportRequest),
            object_id=export_id,
        )
        return notification

    @classmethod
    def inbox(cls, user, *, username=None):
        if username is not None and username != user.username:
            raise NotFound("Not found.")
        return Notification.objects.inbox_for(user).with_display_relations()

    @classmethod
    def unread_count(cls, user):
        return Notification.objects.inbox_for(user).unread().count()

    @classmethod
    def mark_read(cls, user, notification_id):
        inbox = Notification.objects.inbox_for(user)
        notification = get_object_or_404(inbox, pk=notification_id)
        inbox.unread().filter(pk=notification.pk).update(read=True)
        notification.read = True
        return notification

    @classmethod
    def mark_all_read(cls, user):
        return Notification.objects.inbox_for(user).unread().update(read=True)

    @classmethod
    def _subject_key(cls, notification):
        kind = (notification.content_type.app_label, notification.content_type.model)
        try:
            if kind in (("users", "user"), ("gdpr", "exportrequest")):
                return kind, str(UUID(notification.object_id))
            if kind == ("posts", "post"):
                post_id = int(notification.object_id)
                if 0 < post_id <= MAX_POST_ID:
                    return kind, str(post_id)
        except ValueError, TypeError:
            return None
        return None

    @classmethod
    def hydrate_subjects(cls, notifications):
        notifications = list(notifications)
        keys = [cls._subject_key(notification) for notification in notifications]
        ids = defaultdict(set)
        for key in keys:
            if key is not None:
                kind, object_id = key
                ids[kind].add(object_id)

        subjects = {}
        for kind, queryset in (
            (("users", "user"), User.objects.all()),
            (("posts", "post"), Post.objects.select_related("media")),
            (("gdpr", "exportrequest"), ExportRequest.objects.all()),
        ):
            if ids[kind]:
                subjects.update(
                    {
                        (kind, str(obj.pk)): obj
                        for obj in queryset.filter(pk__in=ids[kind])
                    }
                )
        for notification, key in zip(notifications, keys):
            subject = subjects.get(key)
            if (
                isinstance(subject, ExportRequest)
                and subject.user_id != notification.recipient_id
            ):
                subject = None
            notification._notification_subject = subject
        return notifications

    @classmethod
    def notify_follow(cls, follow):
        return cls.notify(
            follow.following, follow.follower, Notification.Type.FOLLOW, follow.follower
        )

    @classmethod
    def remember_vote(cls, vote):
        vote._previous_notification_vote = (
            PostVote.objects.filter(pk=vote.pk).values_list("value", flat=True).first()
            if vote.pk
            else None
        )

    @classmethod
    def notify_vote(cls, vote, *, created):
        if (
            not created
            and getattr(vote, "_previous_notification_vote", None) == vote.value
        ):
            return None
        event_type = {
            PostVote.UPVOTE: Notification.Type.UPVOTE,
            PostVote.DOWNVOTE: Notification.Type.DOWNVOTE,
        }.get(vote.value)
        if event_type is None:
            return None
        return cls.notify(vote.post.author, vote.user, event_type, vote.post)

    @classmethod
    def notify_reply(cls, post):
        if post.parent_id and not post.parent.is_deleted:
            return cls.notify(
                post.parent.author, post.author, Notification.Type.REPLY, post
            )
        return None

    @classmethod
    def notify_post_changed(cls, post, event_type, *, activity_id):
        recipients = User.objects.filter(
            pk__in=Post.objects.participant_author_ids(post)
        )
        for recipient in recipients:
            cls.notify(
                recipient, post.author, event_type, post, activity_id=activity_id
            )

    @classmethod
    def purge_read(cls, *, retention_days, batch_size=1000, max_batches=10):
        cutoff = timezone.now() - timedelta(days=retention_days)
        deleted = 0
        for _ in range(max_batches):
            ids = list(
                Notification.objects.read_before(cutoff)
                .order_by("timestamp", "pk")
                .values_list("pk", flat=True)[:batch_size]
            )
            if not ids:
                break
            count, _ = (
                Notification.objects.read_before(cutoff).filter(pk__in=ids).delete()
            )
            deleted += count
        return deleted
