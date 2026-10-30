import re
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

MENTION_PATTERN = re.compile(r"(?<![\w@])@([A-Za-z0-9_.-]{1,150})(?![\w.-])")
MAX_MENTIONS = 50
MAX_POST_ID = 2**63 - 1


class NotificationService:
    @classmethod
    def notify(cls, recipient, actor, event_type, target):
        aliases = {
            "followed_user": Notification.Type.FOLLOW,
            "liked_post": Notification.Type.LIKE,
            "post_created": Notification.Type.REPLY,
        }
        event_type = aliases.get(event_type, event_type)
        if (
            event_type not in Notification.Type.values
            or event_type == Notification.Type.EXPORT_LINK_EMAILED
        ):
            raise ValueError("Unsupported notification event type.")
        if actor.pk == recipient.pk or not recipient.is_active:
            return None
        if Block.objects.filter(
            Q(blocker=actor, blocked=recipient) | Q(blocker=recipient, blocked=actor)
        ).exists():
            return None
        if (
            hasattr(target, "is_deleted")
            and not type(target).objects.filter(pk=target.pk, is_deleted=False).exists()
        ):
            return None

        content_type = ContentType.objects.get_for_model(target)
        if (
            event_type == Notification.Type.MENTION
            and Notification.objects.filter(
                recipient=recipient,
                actor=actor,
                event_type=Notification.Type.REPLY,
                content_type=content_type,
                object_id=str(target.pk),
            ).exists()
        ):
            return None

        notification, _ = Notification.objects.get_or_create(
            recipient=recipient,
            actor=actor,
            event_type=event_type,
            content_type=content_type,
            object_id=str(target.pk),
        )
        return notification

    @classmethod
    def notify_export_link_emailed(cls, recipient_id, export_id):
        recipient = (
            get_user_model().objects.filter(pk=recipient_id, is_active=True).first()
        )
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
        blocked = Block.objects.filter(blocker=user).values("blocked_id")
        blockers = Block.objects.filter(blocked=user).values("blocker_id")
        return (
            Notification.objects.filter(recipient=user)
            .exclude(actor_id__in=blocked)
            .exclude(actor_id__in=blockers)
            .select_related("actor", "content_type")
            .order_by("-timestamp", "-id")
        )

    @classmethod
    def unread_count(cls, user):
        return cls.inbox(user).filter(read=False).count()

    @classmethod
    def mark_read(cls, user, notification_id):
        inbox = cls.inbox(user)
        notification = get_object_or_404(inbox, pk=notification_id)
        inbox.filter(pk=notification.pk, read=False).update(read=True)
        notification.read = True
        return notification

    @classmethod
    def mark_all_read(cls, user):
        return cls.inbox(user).filter(read=False).update(read=True)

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
            (("users", "user"), get_user_model().objects.all()),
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
        if vote.value == PostVote.UPVOTE and (
            created
            or getattr(vote, "_previous_notification_vote", None) != PostVote.UPVOTE
        ):
            return cls.notify(
                vote.post.author, vote.user, Notification.Type.LIKE, vote.post
            )
        return None

    @classmethod
    def mentioned_names(cls, title, body):
        return set(MENTION_PATTERN.findall(f"{title or ''}\n{body or ''}"))

    @classmethod
    def remember_mentions(cls, post):
        previous = Post.objects.filter(pk=post.pk).values("title", "body").first()
        post._previous_notification_mentions = (
            cls.mentioned_names(previous["title"], previous["body"])
            if previous
            else set()
        )

    @classmethod
    def notify_post(cls, post, *, created):
        if post.is_deleted:
            return
        reply_recipient_id = None
        if created and post.parent_id and not post.parent.is_deleted:
            reply = cls.notify(
                post.parent.author, post.author, Notification.Type.REPLY, post
            )
            if reply is not None:
                reply_recipient_id = reply.recipient_id

        names = cls.mentioned_names(post.title, post.body)
        if not created:
            names -= getattr(post, "_previous_notification_mentions", set())
        recipients = get_user_model().objects.filter(
            username__in=sorted(names)[:MAX_MENTIONS]
        )
        for recipient in recipients:
            if recipient.pk != reply_recipient_id:
                cls.notify(recipient, post.author, Notification.Type.MENTION, post)

    @classmethod
    def purge_read(cls, *, retention_days, batch_size=1000, max_batches=10):
        cutoff = timezone.now() - timedelta(days=retention_days)
        deleted = 0
        for _ in range(max_batches):
            ids = list(
                Notification.objects.filter(read=True, timestamp__lt=cutoff)
                .order_by("timestamp", "pk")
                .values_list("pk", flat=True)[:batch_size]
            )
            if not ids:
                break
            count, _ = Notification.objects.filter(
                pk__in=ids, read=True, timestamp__lt=cutoff
            ).delete()
            deleted += count
        return deleted
