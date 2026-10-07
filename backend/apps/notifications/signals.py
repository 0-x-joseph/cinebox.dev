import re

from django.contrib.auth import get_user_model
from django.db.models.signals import post_save, pre_save
from django.dispatch import receiver

from apps.notifications.models import Notification
from apps.notifications.services import notify
from apps.posts.models import Post
from apps.reactions.models import PostVote
from apps.social.models import Follow

# Usernames, not email addresses; exact username matching, up to 50 recipients.
MENTION_PATTERN = re.compile(r"(?<![\w@])@([A-Za-z0-9_.-]{1,150})(?![\w.-])")
MAX_MENTIONS = 50


def mentioned_names(title, body):
    return set(MENTION_PATTERN.findall(f"{title or ''}\n{body or ''}"))


@receiver(post_save, sender=Follow, dispatch_uid="notifications.follow")
def followed_user(sender, instance, created, raw=False, **kwargs):
    if created and not raw:
        notify(
            instance.following,
            instance.follower,
            Notification.Type.FOLLOW,
            instance.follower,
        )


@receiver(pre_save, sender=PostVote, dispatch_uid="notifications.vote.previous")
def remember_vote(sender, instance, raw=False, **kwargs):
    if not raw:
        instance._previous_notification_vote = (
            PostVote.objects.filter(pk=instance.pk)
            .values_list("value", flat=True)
            .first()
            if instance.pk
            else None
        )


@receiver(post_save, sender=PostVote, dispatch_uid="notifications.vote")
def liked_post(sender, instance, created, raw=False, update_fields=None, **kwargs):
    if raw or (update_fields is not None and "value" not in update_fields):
        return
    if instance.value == PostVote.UPVOTE and (
        created
        or getattr(instance, "_previous_notification_vote", None) != PostVote.UPVOTE
    ):
        notify(
            instance.post.author, instance.user, Notification.Type.LIKE, instance.post
        )


@receiver(pre_save, sender=Post, dispatch_uid="notifications.post.previous")
def remember_mentions(sender, instance, raw=False, update_fields=None, **kwargs):
    if (
        raw
        or not instance.pk
        or (
            update_fields is not None
            and not {"title", "body"}.intersection(update_fields)
        )
    ):
        return
    previous = Post.objects.filter(pk=instance.pk).values("title", "body").first()
    instance._previous_notification_mentions = (
        mentioned_names(previous["title"], previous["body"]) if previous else set()
    )


@receiver(post_save, sender=Post, dispatch_uid="notifications.post")
def post_notifications(
    sender, instance, created, raw=False, update_fields=None, **kwargs
):
    if raw or instance.is_deleted:
        return
    if (
        not created
        and update_fields is not None
        and not {"title", "body"}.intersection(update_fields)
    ):
        return

    reply_recipient_id = None
    if created and instance.parent_id and not instance.parent.is_deleted:
        reply = notify(
            instance.parent.author, instance.author, Notification.Type.REPLY, instance
        )
        if reply is not None:
            reply_recipient_id = reply.recipient_id

    names = mentioned_names(instance.title, instance.body)
    if not created:
        names -= getattr(instance, "_previous_notification_mentions", set())
    for recipient in get_user_model().objects.filter(
        username__in=sorted(names)[:MAX_MENTIONS]
    ):
        if recipient.pk != reply_recipient_id:
            notify(recipient, instance.author, Notification.Type.MENTION, instance)
