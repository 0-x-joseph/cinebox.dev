import hashlib
import json
import uuid
from functools import partial

from django.core.cache import cache
from django.db import transaction

CACHE_VERSION = "v1"


def cache_get(key):
    try:
        return cache.get(key)
    except Exception:
        return None


def cache_set(key, value, timeout):
    try:
        cache.set(key, value, timeout=timeout)
    except Exception:
        pass


def cache_delete(key):
    try:
        cache.delete(key)
    except Exception:
        pass


def cached(key, timeout, loader):
    hit = cache_get(key)
    if hit is not None:
        return hit
    result = loader()
    cache_set(key, result, timeout)
    return result


def params_hash(params):
    raw = json.dumps(params or {}, sort_keys=True, default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def namespace_key(prefix, scope):
    return f"{prefix}:{scope}:generation"


def namespaced_cache_key(prefix, scope, params=None):
    namespace_token = cache_get(namespace_key(prefix, scope)) or "0"
    return f"{prefix}:{scope}:{namespace_token}:{params_hash(params)}"


def cached_namespace(prefix, scope, timeout, loader, *, params=None):
    if transaction.get_connection().in_atomic_block:
        return loader()
    return cached(namespaced_cache_key(prefix, scope, params), timeout, loader)


def _invalidate_namespaces_now(prefix, scopes, timeout):
    for scope in scopes:
        cache_set(namespace_key(prefix, scope), uuid.uuid4().hex, timeout)


def invalidate_namespaces(prefix, scopes, timeout):
    scopes = tuple(dict.fromkeys(scopes))
    if scopes:
        transaction.on_commit(
            partial(_invalidate_namespaces_now, prefix, scopes, timeout)
        )


def cache_get_version(key):
    try:
        value = cache.get(key)
    except Exception:
        return 0
    try:
        return int(value) if value is not None else 0
    except TypeError, ValueError:
        return 0


def cache_bump_version(key, timeout):
    try:
        value = cache.incr(key)
    except ValueError:
        value = 1
        cache.set(key, value, timeout=timeout)
    except Exception:
        return None
    try:
        cache.touch(key, timeout)
    except Exception:
        pass
    return value
