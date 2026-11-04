import hashlib
import json
from unittest.mock import Mock, patch

from django.core.cache import cache
from django.db import transaction
from django.test import SimpleTestCase, TransactionTestCase

from core.cache import (
    cached_namespace,
    invalidate_namespaces,
    namespace_key,
    namespaced_cache_key,
    params_hash,
)


class CacheFingerprintTests(SimpleTestCase):
    def test_cache_fingerprint_uses_sha256(self):
        params = {"page": 2, "sort": "popularity.desc"}
        raw = json.dumps(params, sort_keys=True, default=str).encode("utf-8")
        self.assertEqual(params_hash(params), hashlib.sha256(raw).hexdigest())
        self.assertEqual(len(params_hash(params)), 64)

    def test_parameter_order_does_not_change_fingerprint(self):
        self.assertEqual(
            params_hash({"page": 1, "genre": 28}),
            params_hash({"genre": 28, "page": 1}),
        )

    def test_different_filters_have_different_fingerprints(self):
        self.assertNotEqual(params_hash({"genre": 28}), params_hash({"genre": 16}))

    def test_none_matches_empty_parameters(self):
        self.assertEqual(params_hash(None), params_hash({}))


class NamespaceCacheTests(TransactionTestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)

    def test_reads_reuse_cached_values_and_separate_query_parameters(self):
        loader = Mock(return_value={"count": 0})
        for _ in range(2):
            self.assertEqual(
                cached_namespace("test:v1", "scope", 60, loader), {"count": 0}
            )
        loader.assert_called_once()
        self.assertNotEqual(
            namespaced_cache_key("test:v1", "scope", {"limit": 1}),
            namespaced_cache_key("test:v1", "scope", {"limit": 2}),
        )

    def test_invalidation_is_scoped_deduplicated_and_waits_for_outer_commit(self):
        key = namespace_key("test:v1", "scope")
        before = namespaced_cache_key("test:v1", "scope")
        unrelated = namespaced_cache_key("test:v1", "other")
        with patch("core.cache.cache_set", wraps=cache.set) as write:
            with transaction.atomic():
                invalidate_namespaces("test:v1", ["scope", "scope"], 60)
                self.assertIsNone(cache.get(key))
                write.assert_not_called()
            write.assert_called_once()
        self.assertNotEqual(namespaced_cache_key("test:v1", "scope"), before)
        self.assertEqual(namespaced_cache_key("test:v1", "other"), unrelated)

    def test_savepoint_rollback_discards_invalidation(self):
        before = namespaced_cache_key("test:v1", "scope")
        with transaction.atomic():
            with self.assertRaises(RuntimeError):
                with transaction.atomic():
                    invalidate_namespaces("test:v1", ["scope"], 60)
                    raise RuntimeError("rollback")
        self.assertEqual(namespaced_cache_key("test:v1", "scope"), before)

    def test_transaction_reads_bypass_both_warm_and_missing_caches(self):
        self.assertEqual(
            cached_namespace("test:v1", "scope", 60, lambda: "cached"), "cached"
        )
        with transaction.atomic():
            self.assertEqual(
                cached_namespace("test:v1", "scope", 60, lambda: "local"), "local"
            )
            cached_namespace("test:v1", "missing", 60, lambda: "not published")
        self.assertEqual(
            cached_namespace("test:v1", "scope", 60, lambda: "wrong"), "cached"
        )
        self.assertEqual(
            cached_namespace("test:v1", "missing", 60, lambda: "fresh"), "fresh"
        )

    def test_successive_invalidations_never_reuse_a_namespace_token(self):
        keys = set()
        for _ in range(3):
            invalidate_namespaces("test:v1", ["scope"], 60)
            keys.add(namespaced_cache_key("test:v1", "scope"))
        self.assertEqual(len(keys), 3)

    def test_cache_failure_does_not_prevent_other_scopes_being_invalidated(self):
        original_set = cache.set

        def fail_one(key, value, timeout):
            if "broken" in key:
                raise ConnectionError("offline")
            return original_set(key, value, timeout)

        with patch("core.cache.cache.set", side_effect=fail_one):
            invalidate_namespaces("test:v1", ["broken", "working"], 60)
        self.assertIsNotNone(cache.get(namespace_key("test:v1", "working")))

    def test_namespace_helpers_reuse_existing_metadata_and_cached_results(self):
        metadata_key = "test:v1:scope:generation"
        data_key = f"test:v1:scope:existing-token:{params_hash(None)}"
        cache.set(metadata_key, "existing-token", 60)
        cache.set(data_key, "existing result", 60)
        self.assertEqual(namespace_key("test:v1", "scope"), metadata_key)
        self.assertEqual(namespaced_cache_key("test:v1", "scope"), data_key)
        loader = Mock(return_value="fresh result")
        self.assertEqual(
            cached_namespace("test:v1", "scope", 60, loader), "existing result"
        )
        loader.assert_not_called()
        invalidate_namespaces("test:v1", ["scope"], 60)
        self.assertNotEqual(cache.get(metadata_key), "existing-token")
        self.assertEqual(
            cached_namespace("test:v1", "scope", 60, loader), "fresh result"
        )
        loader.assert_called_once()
