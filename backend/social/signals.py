from django.db.models.signals import post_save, post_delete
from django.dispatch import receiver
from social.models import Follow
from django.db.models import F
from django.contrib.auth import get_user_model

User = get_user_model()


@receiver(post_save, sender=Follow)
def increment_follow_count(sender, instance, created=False, **kwargs):
    if created:
        User.objects.filter(pk=instance.follower.id).update(
            following_count=F("following_count") + 1
        )
        User.objects.filter(pk=instance.following.id).update(
            followers_count=F("followers_count") + 1
        )


@receiver(post_delete, sender=Follow)
def decrement_follow_count(sender, instance, deleted=False, **kwargs):
    if deleted:
        if User.objects.get(pk=instance.follower.id).following_count > 0:
            User.objects.filter(pk=instance.follower.id).update(
                following_count=F("following_count") - 1
            )
        if User.objects.get(pk=instance.following.id).followers_count > 0:
            User.objects.filter(pk=instance.following.id).update(
                followers_count=F("followers_count") - 1
            )
