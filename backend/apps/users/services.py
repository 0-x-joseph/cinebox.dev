from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.db.models import Q

from apps.social.models import Block
from apps.users.serializers import UserPublicSerializer
from core.cache import CACHE_VERSION, cache_delete, cached

User = get_user_model()

PROFILE_TTL = 300


def _public_profile_key(username):
    return f"users:public:{CACHE_VERSION}:v2:{username}"


def enforce_profile_content_access(owner, viewer):
    authenticated = viewer is not None and viewer.is_authenticated
    if authenticated and owner.pk == viewer.pk:
        return
    if owner.is_private:
        raise PermissionDenied("This profile is private.")
    if (
        authenticated
        and Block.objects.filter(
            Q(blocker=owner, blocked=viewer) | Q(blocker=viewer, blocked=owner)
        ).exists()
    ):
        raise PermissionDenied("This profile is not available.")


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
