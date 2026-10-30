from functools import partial

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from rest_framework.exceptions import NotAuthenticated, ValidationError

from apps.social.models import Block
from apps.users.serializers import UserPublicSerializer
from core.cache import CACHE_VERSION, cache_delete, cache_get, cache_set

User = get_user_model()

PROFILE_TTL = 300


def _public_profile_key(username):
    return f"users:public:{CACHE_VERSION}:v3:{username}"


class UserService:
    @classmethod
    def get_profile(cls, username, *, viewer=None):
        owner = get_object_or_404(User, username=username)
        if owner.is_private and not (viewer is not None and viewer.is_authenticated):
            raise NotAuthenticated("Sign in to view this profile.")

        key = _public_profile_key(username)
        profile = cache_get(key)
        if not isinstance(profile, dict) or profile.get("id") != str(owner.pk):
            profile = UserPublicSerializer(owner).data
            cache_set(key, profile, PROFILE_TTL)
        return profile

    @classmethod
    def update_profile(cls, user, *, validated_data):
        try:
            with transaction.atomic():
                current = User.objects.select_for_update().get(pk=user.pk)
                old_username = current.username
                if validated_data:
                    for field, value in validated_data.items():
                        setattr(current, field, value)
                    current.save(update_fields=[*validated_data, "updated_at"])
                    cls.invalidate_profile_details(current, old_username=old_username)
        except IntegrityError as exc:
            cause = exc.__cause__
            constraint = getattr(getattr(cause, "diag", None), "constraint_name", None)
            if constraint == "users_user_username_key" or str(cause) == (
                "UNIQUE constraint failed: users_user.username"
            ):
                raise ValidationError(
                    {"username": ["A user with that username already exists."]}
                ) from exc
            raise
        return current

    @classmethod
    def invalidate_profile(cls, username):
        transaction.on_commit(partial(cache_delete, _public_profile_key(username)))

    @classmethod
    def invalidate_profile_details(cls, user, *, old_username=None):
        from apps.social.services.follow import FollowService

        cls.invalidate_profile(user.username)
        if old_username and old_username != user.username:
            cls.invalidate_profile(old_username)
        FollowService.invalidate_profile_lists(user, old_username=old_username)

    @classmethod
    def enforce_profile_content_access(cls, owner, viewer):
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
