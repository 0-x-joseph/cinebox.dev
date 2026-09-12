from apps.social.models import Follow
from django.contrib.auth import get_user_model

User = get_user_model()


def follow_user(follower, target_user):
    follow_obj, created = Follow.objects.get_or_create(
        follower=follower, following=target_user
    )

    return follow_obj, created


def unfollow_user(follower, target_user):
    delete_count, _ = Follow.objects.filter(
        follower=follower, following=target_user
    ).delete()

    return delete_count > 0


def is_following(follower, target_user):
    return Follow.objects.filter(follower=follower, following=target_user).exists()


def get_following(user):
    return Follow.objects.filter(follower=user).select_related("following")


def get_followers(user):
    return Follow.objects.filter(following=user).select_related("follower")


def get_following_count(user):
    return User.objects.get(pk=user.id).following_count


def get_followers_count(user):
    return User.objects.get(pk=user.id).followers_count
