from functools import partial

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Q

from apps.activity.choices import EventType
from apps.activity.services import log
from apps.social.models import Block, Follow
from apps.social.serializers import FollowSerializer
from apps.social.services.common import lock_user_pair
from apps.users.services import UserService
from core.cache import CACHE_VERSION, cache_delete, cached

User = get_user_model()

FOLLOW_LIST_TTL = 300


def _following_list_key(username):
    return f"social:followings:{CACHE_VERSION}:{username}"


def _followers_list_key(username):
    return f"social:followers:{CACHE_VERSION}:{username}"


class FollowService:
    @classmethod
    def _clear_list_caches(cls, usernames):
        for username in usernames:
            cache_delete(_following_list_key(username))
            cache_delete(_followers_list_key(username))

    @classmethod
    def invalidate_profile_lists(cls, user, *, old_username=None):
        usernames = {user.username}
        if old_username:
            usernames.add(old_username)
        pairs = Follow.objects.filter(Q(follower=user) | Q(following=user)).values_list(
            "follower__username", "following__username"
        )
        for follower, following in pairs:
            usernames.update((follower, following))
        transaction.on_commit(partial(cls._clear_list_caches, usernames))

    @classmethod
    def invalidate_follow_caches(cls, user_a, user_b):
        usernames = {user_a.username, user_b.username}
        transaction.on_commit(partial(cls._clear_list_caches, usernames))
        for user in (user_a, user_b):
            UserService.invalidate_profile(user.username)

    @classmethod
    @transaction.atomic
    def follow_user(cls, follower, target_user):
        lock_user_pair(follower, target_user)
        if Block.objects.filter(
            Q(blocker=follower, blocked=target_user)
            | Q(blocker=target_user, blocked=follower)
        ).exists():
            raise PermissionDenied("Following is not allowed between blocked users.")
        follow, created = Follow.objects.get_or_create(
            follower=follower, following=target_user
        )
        if created:
            cls.invalidate_follow_caches(follower, target_user)
        return follow, created

    @classmethod
    @transaction.atomic
    def unfollow_user(cls, follower, target_user):
        lock_user_pair(follower, target_user)
        deleted, _ = Follow.objects.filter(
            follower=follower, following=target_user
        ).delete()
        if deleted:
            cls.invalidate_follow_caches(follower, target_user)
        return deleted > 0

    @classmethod
    @transaction.atomic
    def toggle_follow(cls, follower, target_user, *, activity_logger=None):
        lock_user_pair(follower, target_user)
        if cls.is_following(follower, target_user):
            cls.unfollow_user(follower, target_user)
            follow_status = "unfollowed"
            event_type = EventType.UNFOLLOWED_USER
        else:
            cls.follow_user(follower, target_user)
            follow_status = "followed"
            event_type = EventType.FOLLOWED_USER

        if activity_logger is None:
            activity_logger = partial(log, follower)
        activity_logger(event_type, {"target_user_id": str(target_user.pk)})
        return follow_status

    @classmethod
    def is_following(cls, follower, target_user):
        return Follow.objects.filter(follower=follower, following=target_user).exists()

    @classmethod
    def get_following(cls, user):
        return Follow.objects.filter(follower=user).select_related(
            "following", "follower"
        )

    @classmethod
    def get_followers(cls, user):
        return Follow.objects.filter(following=user).select_related(
            "follower", "following"
        )

    @classmethod
    def get_following_count(cls, user):
        return User.objects.get(pk=user.id).following_count

    @classmethod
    def get_followers_count(cls, user):
        return User.objects.get(pk=user.id).followers_count

    @classmethod
    def get_following_list(cls, user):
        def load():
            return FollowSerializer(cls.get_following(user), many=True).data

        return cached(_following_list_key(user.username), FOLLOW_LIST_TTL, load)

    @classmethod
    def get_followers_list(cls, user):
        def load():
            return FollowSerializer(cls.get_followers(user), many=True).data

        return cached(_followers_list_key(user.username), FOLLOW_LIST_TTL, load)
