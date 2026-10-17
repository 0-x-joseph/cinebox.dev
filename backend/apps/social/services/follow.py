from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Q

from apps.social.models import Block, Follow
from apps.social.serializers import FollowSerializer
from apps.social.services.block import lock_user_pair
from core.cache import CACHE_VERSION, cache_delete, cached

User = get_user_model()

FOLLOW_LIST_TTL = 300


@transaction.atomic
def follow_user(follower, target_user):
    lock_user_pair(follower, target_user)
    # Authorization must use committed DB state, not a cached negative block.
    if Block.objects.filter(
        Q(blocker=follower, blocked=target_user)
        | Q(blocker=target_user, blocked=follower)
    ).exists():
        raise PermissionDenied("Following is not allowed between blocked users.")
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
    return Follow.objects.filter(follower=user).select_related("following", "follower")


def get_followers(user):
    return Follow.objects.filter(following=user).select_related("follower", "following")


def get_following_count(user):
    return User.objects.get(pk=user.id).following_count


def get_followers_count(user):
    return User.objects.get(pk=user.id).followers_count


def _following_list_key(username):
    return f"social:followings:{CACHE_VERSION}:{username}"


def _followers_list_key(username):
    return f"social:followers:{CACHE_VERSION}:{username}"


def get_following_list(user):
    def load():
        follows = get_following(user)
        return FollowSerializer(follows, many=True).data

    return cached(_following_list_key(user.username), FOLLOW_LIST_TTL, load)


def get_followers_list(user):
    def load():
        follows = get_followers(user)
        return FollowSerializer(follows, many=True).data

    return cached(_followers_list_key(user.username), FOLLOW_LIST_TTL, load)


def invalidate_follow_caches(user_a, user_b):
    for user in (user_a, user_b):
        cache_delete(_following_list_key(user.username))
        cache_delete(_followers_list_key(user.username))
