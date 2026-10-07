from collections import defaultdict
from uuid import UUID

from django.contrib.auth import get_user_model
from django.contrib.contenttypes.models import ContentType
from django.db.models import Q

from apps.notifications.models import Notification
from apps.social.models import Block


def notify(recipient, actor, event_type, target):
    """Insert once per actor/recipient/event/target; no self or blocked alerts.

    Signal handlers call this synchronously, inside the action's transaction.
    Consequently rolling back a follow, reply, or vote rolls back its alert too.
    The uniqueness constraint prevents retries/repeated actions from spamming.
    """
    aliases = {
        "followed_user": Notification.Type.FOLLOW,
        "liked_post": Notification.Type.LIKE,
        "post_created": Notification.Type.REPLY,
    }
    event_type = aliases.get(event_type, event_type)
    if event_type not in Notification.Type.values:
        raise ValueError("Unsupported notification event type.")
    if actor.pk == recipient.pk or not recipient.is_active:
        return None
    if Block.objects.filter(
        Q(blocker=actor, blocked=recipient) | Q(blocker=recipient, blocked=actor)
    ).exists():
        return None
    # Callers can hold a stale Post instance after a soft-delete. Check the
    # persisted row too rather than trusting only the instance's flag.
    if (
        hasattr(target, "is_deleted")
        and not type(target).objects.filter(pk=target.pk, is_deleted=False).exists()
    ):
        return None

    # A reply and an explicit mention in the same reply are one alert, including
    # when a mention is introduced by a later edit of that reply.
    if (
        event_type == Notification.Type.MENTION
        and Notification.objects.filter(
            recipient=recipient,
            actor=actor,
            event_type=Notification.Type.REPLY,
            content_type=ContentType.objects.get_for_model(target),
            object_id=str(target.pk),
        ).exists()
    ):
        return None

    obj, _ = Notification.objects.get_or_create(
        recipient=recipient,
        actor=actor,
        event_type=event_type,
        content_type=ContentType.objects.get_for_model(target),
        object_id=str(target.pk),
    )
    return obj


def get_user_notifications(user_id):
    """Lazy inbox query; pagination must happen before target hydration.

    No serialized-inbox cache: names, avatars, posts and block relationships
    must reflect their current state even when edited outside this app.
    """
    blocked = Block.objects.filter(blocker_id=user_id).values("blocked_id")
    blockers = Block.objects.filter(blocked_id=user_id).values("blocker_id")
    return (
        Notification.objects.filter(recipient_id=user_id)
        .exclude(actor_id__in=blocked)
        .exclude(actor_id__in=blockers)
        .select_related("actor", "content_type")
        .order_by("-timestamp", "-id")
    )


def hydrate_subjects(notifications):
    """Batch-load generic targets for a single page, including post media.

    A GenericForeignKey alone otherwise issues one query per item. Unknown or
    deleted targets resolve to None instead of breaking the entire inbox.
    """
    from apps.posts.models import Post

    ids = defaultdict(set)
    for notification in notifications:
        kind = (notification.content_type.app_label, notification.content_type.model)
        try:
            if kind == ("users", "user"):
                ids[kind].add(UUID(notification.object_id))
            elif kind == ("posts", "post"):
                ids[kind].add(int(notification.object_id))
        except (ValueError, TypeError):
            continue

    subjects = {}
    for kind, queryset in (
        (("users", "user"), get_user_model().objects.all()),
        (("posts", "post"), Post.objects.select_related("media")),
    ):
        if ids[kind]:
            subjects.update(
                {(kind, str(obj.pk)): obj for obj in queryset.filter(pk__in=ids[kind])}
            )
    for notification in notifications:
        kind = (notification.content_type.app_label, notification.content_type.model)
        notification._notification_subject = subjects.get(
            (kind, notification.object_id)
        )
    return notifications
