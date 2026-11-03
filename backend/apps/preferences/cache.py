import uuid
from functools import partial

from django.db import transaction

from core.cache import CACHE_VERSION, cache_get, cache_set, cached, params_hash

MEDIA_STATS_TTL = 60 * 5
USER_SUMMARY_TTL = 60 * 5
TOP_RATED_TTL = 60 * 2
GENERATION_TTL = 60 * 60 * 24 * 30


def _generation_key(scope):
    return f"pref:{CACHE_VERSION}:{scope}:generation"


def _key(scope, params):
    generation = cache_get(_generation_key(scope)) or "0"
    return f"pref:{CACHE_VERSION}:{scope}:{generation}:{params_hash(params)}"


def read(scope, timeout, loader, *, params=None):
    if transaction.get_connection().in_atomic_block:
        return loader()
    return cached(_key(scope, params), timeout, loader)


def _invalidate_now(media_ids, user_id):
    scopes = [f"media:{media_id}" for media_id in media_ids]
    if media_ids:
        scopes.append("top")
    if user_id is not None:
        scopes.append(f"user:{user_id}")
    for scope in scopes:
        cache_set(_generation_key(scope), uuid.uuid4().hex, GENERATION_TTL)


def invalidate(*, media_ids=(), user_id=None):
    media_ids = tuple(dict.fromkeys(media_ids))
    transaction.on_commit(partial(_invalidate_now, media_ids, user_id))
