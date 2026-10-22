"""Executed inside the actual Compose API container, never imported by the app.

Creates explicitly marked test accounts; no application settings/policy changes.
The caller captures stdout privately into a gitignored Postman environment.
"""

import json
import os
import secrets

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "core.settings")

import django

django.setup()

from allauth.account.forms import default_token_generator
from allauth.account.models import EmailAddress, EmailConfirmationHMAC
from allauth.account.utils import user_pk_to_url_str
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth import BACKEND_SESSION_KEY, HASH_SESSION_KEY, SESSION_KEY
from django.contrib.sessions.backends.db import SessionStore

from apps.media.models import Media

User = get_user_model()
tag = secrets.token_hex(5)
values = {"fixture_tag": tag}
for actor in ("owner", "attacker", "other", "mfa", "reset", "pending", "recovery"):
    username = f"pm_{actor}_{tag}"
    password = secrets.token_urlsafe(24) + "!aA7"
    user = User.objects.create_user(
        username=username,
        email=f"{username}@example.invalid",
        password=password,
        bio=f"Cinebox Postman fixture {tag}; synthetic development test account.",
    )
    address = EmailAddress.objects.create(
        user=user, email=user.email, primary=True, verified=actor != "pending"
    )
    values.update({f"{actor}_username": username, f"{actor}_password": password,
                   f"{actor}_id": str(user.pk), f"{actor}_email": user.email})
    if actor == "pending":
        values["email_confirmation_key"] = EmailConfirmationHMAC(address).key
    if actor == "reset":
        values["password_reset_uid"] = user_pk_to_url_str(user)
        values["password_reset_token"] = default_token_generator.make_token(user)
    if actor == "owner":
        session = SessionStore()
        session[SESSION_KEY] = str(user.pk)
        session[BACKEND_SESSION_KEY] = "django.contrib.auth.backends.ModelBackend"
        session[HASH_SESSION_KEY] = user.get_session_auth_hash()
        session.save()
        values["owner_session_cookie"] = session.session_key
        values["session_cookie_name"] = settings.SESSION_COOKIE_NAME
movie = Media.objects.filter(media_type="movie").order_by("tmdb_id").first()
values["movie_tmdb_id"] = str(movie.tmdb_id) if movie else "550"
values["media_id"] = movie.pk if movie else ""
values["tv_tmdb_id"] = "1396"
values["email_verification_policy"] = settings.ACCOUNT_EMAIL_VERIFICATION
print("POSTMAN_FIXTURES=" + json.dumps(values))
