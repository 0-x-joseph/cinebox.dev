import hashlib
import json

from django.core.cache import cache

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
    """Stable cache-key fingerprint; never a credential or authentication token."""
    raw = json.dumps(params or {}, sort_keys=True, default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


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
    """Atomically bump a version counter, returning the new value.

    Version counters gate cache invalidation (bump => old keys unreachable), so
    the read-modify-write must be a single atomic INCR. Two concurrent
    invalidations that both read N and write N+1 would collapse into one bump
    and leave a stale key reachable.
    """
    try:
        value = cache.incr(key)
    except ValueError:
        # Key missing (first bump) or non-integer: start the counter.
        value = 1
        cache.set(key, value, timeout=timeout)
    except Exception:
        return None
    try:
        cache.touch(key, timeout)
    except Exception:
        pass
    return value
