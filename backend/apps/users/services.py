from django.contrib.auth import get_user_model

from apps.users.serializers import UserPublicSerializer
from core.cache import CACHE_VERSION, cache_delete, cached

User = get_user_model()

PROFILE_TTL = 300


def _public_profile_key(username):
    return f"users:public:{CACHE_VERSION}:{username}"


def get_public_profile(username):
    def load():
        try:
            user = User.objects.get(username=username)
        except User.DoesNotExist:
            return None
        if user.is_private:
            return {"private": True}
        return {"private": False, "data": UserPublicSerializer(user).data}

    return cached(_public_profile_key(username), PROFILE_TTL, load)


def invalidate_user_profile(username):
    cache_delete(_public_profile_key(username))
