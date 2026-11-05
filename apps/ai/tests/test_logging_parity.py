import json
import logging
import unittest

from app.core.logging import _build_formatter


class ECSLoggingParityTests(unittest.TestCase):
    """Pin the serialized document to the shape the backend service emits."""

    def setUp(self):
        record = logging.LogRecord(
            "trans", logging.INFO, __file__, 1, "Added", None, None
        )
        record.__dict__.update(
            {
                "movie.id": "m-1",
                "watchlist.id": "w-1",
                "http.request.id": "req-1",
                "http.request.method": "GET",
                "url.path": "/api/v1/movies/1/",
                "http.response.status_code": 200,
            }
        )
        self.line = _build_formatter().format(record)
        self.document = json.loads(self.line)

    def test_groups_are_nested_objects_not_flat_dotted_keys(self):
        self.assertIsInstance(self.document["log"], dict)
        self.assertEqual(self.document["log"]["level"], "info")
        self.assertEqual(self.document["log"]["logger"], "trans")
        self.assertIn("origin", self.document["log"])
        self.assertEqual(self.document["service"]["name"], "ai")
        self.assertIn("environment", self.document["service"])
        self.assertEqual(self.document["event"]["dataset"], "ai.application")
        self.assertEqual(self.document["http"]["request"]["id"], "req-1")
        self.assertEqual(self.document["http"]["request"]["method"], "GET")
        self.assertEqual(self.document["http"]["response"]["status_code"], 200)
        self.assertEqual(self.document["url"]["path"], "/api/v1/movies/1/")

        for flat in (
            "log.level",
            "log.logger",
            "service.name",
            "event.dataset",
            "http.request.id",
            "url.path",
        ):
            self.assertNotIn(flat, self.document)

    def test_ecs_defaults_and_domain_extras_match_the_backend(self):
        self.assertEqual(self.document["ecs.version"], "1.6.0")
        self.assertIsInstance(self.document["process"]["pid"], int)
        self.assertIn("name", self.document["process"]["thread"])
        self.assertIn("name", self.document["host"])
        self.assertEqual(self.document["movie"]["id"], "m-1")
        self.assertEqual(self.document["watchlist"]["id"], "w-1")

    def test_document_is_compact_sorted_and_timestamp_first(self):
        self.assertTrue(self.line.startswith('{"@timestamp":"'))
        self.assertNotIn(", ", self.line)
        keys = list(self.document)
        self.assertEqual(keys[0], "@timestamp")
        self.assertEqual(keys[1:], sorted(keys[1:]))


if __name__ == "__main__":
    unittest.main()
