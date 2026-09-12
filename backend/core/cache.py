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
    raw = json.dumps(params or {}, sort_keys=True, default=str)
    return hashlib.md5(raw.encode("utf-8")).hexdigest()
