from django.db.models.signals import post_save, pre_save
from django.dispatch import receiver

from apps.notifications.services import NotificationService
from apps.reactions.models import PostVote
from apps.social.models import Follow


@receiver(post_save, sender=Follow, dispatch_uid="notifications.follow")
def followed_user(sender, instance, created, raw=False, **kwargs):
    if created and not raw:
        NotificationService.notify_follow(instance)


@receiver(pre_save, sender=PostVote, dispatch_uid="notifications.vote.previous")
def remember_vote(sender, instance, raw=False, **kwargs):
    if not raw:
        NotificationService.remember_vote(instance)


@receiver(post_save, sender=PostVote, dispatch_uid="notifications.vote")
def liked_post(sender, instance, created, raw=False, update_fields=None, **kwargs):
    if raw or (update_fields is not None and "value" not in update_fields):
        return
    NotificationService.notify_vote(instance, created=created)
