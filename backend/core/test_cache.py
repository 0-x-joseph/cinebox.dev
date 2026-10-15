import hashlib
import json

from django.test import SimpleTestCase

from core.cache import params_hash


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
