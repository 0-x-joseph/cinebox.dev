import datetime
import gzip
import json
import os
import tempfile
import unittest
import urllib.error
from unittest.mock import patch, MagicMock

import psycopg
from app.core.config import get_settings
from app.core.db import get_postgres_connection, validate_test_database
from app.repositories.ingest_queue import IngestQueueRepository
from scripts.build_id_queue import (
    stream_export_records,
    resolve_export_url,
    process_content_type,
)


class TestBuildIdQueue(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.settings = get_settings()
        db_url = os.getenv("TEST_DB_URL")
        if not db_url:
            raise unittest.SkipTest("TEST_DB_URL not set (skipping DB integration tests)")
        validate_test_database(db_url)
        cls.settings.database_url = db_url
        cls.conn = get_postgres_connection(cls.settings)
        IngestQueueRepository(cls.conn).init_schema()

    @classmethod
    def tearDownClass(cls):
        cls.conn.close()

    def setUp(self):
        with self.conn.cursor() as cur:
            cur.execute("DELETE FROM ingest_queue WHERE tmdb_id >= 880000000")
            self.conn.commit()

    def tearDown(self):
        with self.conn.cursor() as cur:
            cur.execute("DELETE FROM ingest_queue WHERE tmdb_id >= 880000000")
            self.conn.commit()

    def test_stream_export_records_from_gzip(self):
        sample_records = [
            {"id": 880000001, "original_title": "Film A", "popularity": 12.5, "adult": False},
            {"id": 880000002, "original_title": "Film B", "popularity": 45.0, "adult": True},
            {"id": 880000003, "original_title": "Film C", "popularity": 3.2, "adult": False},
        ]
        with tempfile.NamedTemporaryFile(suffix=".json.gz", delete=False) as tmp:
            tmp_path = tmp.name
            with gzip.open(tmp_path, "wt", encoding="utf-8") as gz:
                for r in sample_records:
                    gz.write(json.dumps(r) + "\n")

        try:
            read_records = list(stream_export_records(tmp_path))
            self.assertEqual(len(read_records), 3)
            self.assertEqual(read_records[0]["id"], 880000001)
            self.assertEqual(read_records[1]["adult"], True)
        finally:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)

    def test_process_content_type_filtering_and_ranking(self):
        # Insert one ID into ingest_queue already to test already_queued filter
        with self.conn.cursor() as cur:
            cur.execute(
                "INSERT INTO ingest_queue (tmdb_id, content_type, popularity, status) VALUES (880000002, 'movie', 50.0, 'pending')"
            )
            self.conn.commit()

        sample_records = [
            {"id": 880000001, "original_title": "High Pop", "popularity": 100.0, "adult": False},
            {"id": 880000002, "original_title": "Already in Queue", "popularity": 50.0, "adult": False},
            {"id": 880000003, "original_title": "Adult Film", "popularity": 75.0, "adult": True},
            {"id": 880000004, "original_title": "Low Pop", "popularity": 10.0, "adult": False},
            {"id": 880000005, "original_title": "Mid Pop", "popularity": 30.0, "adult": False},
        ]
        with tempfile.NamedTemporaryFile(suffix=".json.gz", delete=False) as tmp:
            tmp_path = tmp.name
            with gzip.open(tmp_path, "wt", encoding="utf-8") as gz:
                for r in sample_records:
                    gz.write(json.dumps(r) + "\n")

        try:
            # Request top 2 movies
            stats = process_content_type(
                conn=self.conn,
                content_type="movie",
                target_count=2,
                min_popularity=5.0,
                source_url_or_file=tmp_path,
                dry_run=False,
            )

            self.assertEqual(stats["total_read"], 5)
            self.assertEqual(stats["dropped_adult"], 1)
            self.assertEqual(stats["dropped_already_queued"], 1)
            self.assertEqual(stats["valid_candidates_found"], 3)
            self.assertEqual(stats["selected_for_queue"], 2)
            self.assertEqual(stats["enqueued"], 2)

            with self.conn.cursor() as cur:
                cur.execute(
                    "SELECT tmdb_id, popularity FROM ingest_queue WHERE tmdb_id IN (880000001, 880000005) ORDER BY popularity DESC"
                )
                rows = cur.fetchall()
                self.assertEqual(len(rows), 2)
                self.assertEqual(rows[0]["tmdb_id"] if isinstance(rows[0], dict) else rows[0][0], 880000001)
                self.assertEqual(rows[1]["tmdb_id"] if isinstance(rows[1], dict) else rows[1][0], 880000005)
        finally:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)

    def test_dry_run_mode(self):
        sample_records = [
            {"id": 880000010, "original_title": "Dry Run Item", "popularity": 80.0, "adult": False}
        ]
        with tempfile.NamedTemporaryFile(suffix=".json.gz", delete=False) as tmp:
            tmp_path = tmp.name
            with gzip.open(tmp_path, "wt", encoding="utf-8") as gz:
                for r in sample_records:
                    gz.write(json.dumps(r) + "\n")

        try:
            stats = process_content_type(
                conn=self.conn,
                content_type="movie",
                target_count=10,
                source_url_or_file=tmp_path,
                dry_run=True,
            )
            self.assertEqual(stats["enqueued"], 0)
            self.assertEqual(stats["selected_for_queue"], 1)

            with self.conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) AS cnt FROM ingest_queue WHERE tmdb_id = 880000010")
                row = cur.fetchone()
                count = row["cnt"] if isinstance(row, dict) else row[0]
                self.assertEqual(count, 0)
        finally:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)

    @patch("urllib.request.urlopen")
    def test_date_fallback(self, mock_urlopen):
        # Simulate: first 2 dates return HTTP 403 / 404, 3rd date returns 200 OK
        resp_200 = MagicMock()
        resp_200.status = 200
        resp_200.__enter__.return_value = resp_200

        mock_urlopen.side_effect = [
            urllib.error.HTTPError("url", 403, "Forbidden", {}, None),
            urllib.error.HTTPError("url", 404, "Not Found", {}, None),
            resp_200,
        ]

        start_date = datetime.date(2026, 9, 30)
        url, date_str = resolve_export_url("movie", start_date=start_date, max_fallback_days=5)
        self.assertEqual(date_str, "09_28_2026")
        self.assertIn("movie_ids_09_28_2026.json.gz", url)


if __name__ == "__main__":
    unittest.main()
