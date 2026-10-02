import os
import unittest
import psycopg
from app.core.config import get_settings
from app.core.db import get_postgres_connection, validate_test_database
from app.repositories.ingest_queue import IngestQueueRepository


class TestIngestQueueRepository(unittest.TestCase):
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
        with cls.conn.cursor() as cur:
            cur.execute("CREATE TEMP TABLE test_ingest_queue (LIKE ingest_queue INCLUDING ALL);")
            cls.conn.commit()
        cls.repo = IngestQueueRepository(cls.conn, table_name="test_ingest_queue")

    @classmethod
    def tearDownClass(cls):
        with cls.conn.cursor() as cur:
            cur.execute("DROP TABLE IF EXISTS test_ingest_queue;")
            cls.conn.commit()
        cls.conn.close()

    def setUp(self):
        with self.conn.cursor() as cur:
            cur.execute("TRUNCATE TABLE test_ingest_queue;")
            self.conn.commit()

    def tearDown(self):
        with self.conn.cursor() as cur:
            cur.execute("TRUNCATE TABLE test_ingest_queue;")
            self.conn.commit()

    def test_enqueue_and_ignore_duplicates(self):
        candidates = [
            {"tmdb_id": 990000001, "content_type": "movie", "popularity": 15.5},
            {"tmdb_id": 990000002, "content_type": "tv", "popularity": 45.2},
            {"tmdb_id": 990000003, "content_type": "movie", "popularity": 2.1},
        ]
        inserted = self.repo.enqueue_candidates(candidates)
        self.assertEqual(inserted, 3)

        # Enqueue with duplicates + 1 new item
        more_candidates = [
            {"tmdb_id": 990000001, "content_type": "movie", "popularity": 99.0}, # duplicate
            {"tmdb_id": 990000004, "content_type": "tv", "popularity": 10.0}, # new
        ]
        inserted2 = self.repo.enqueue_candidates(more_candidates)
        self.assertEqual(inserted2, 1)

    def test_claim_next_batch_order_and_state(self):
        candidates = [
            {"tmdb_id": 990000010, "content_type": "movie", "popularity": 10.0},
            {"tmdb_id": 990000011, "content_type": "movie", "popularity": 50.0},
            {"tmdb_id": 990000012, "content_type": "movie", "popularity": 30.0},
        ]
        self.repo.enqueue_candidates(candidates)

        batch = self.repo.claim_next_batch(limit=2)
        self.assertEqual(len(batch), 2)
        # Should be ordered by popularity DESC (50.0 then 30.0)
        self.assertEqual(batch[0]["tmdb_id"], 990000011)
        self.assertEqual(batch[0]["attempts"], 1)
        self.assertEqual(batch[0]["status"], "in_progress")
        self.assertEqual(batch[1]["tmdb_id"], 990000012)

        # Claiming again should get the remaining pending item
        batch2 = self.repo.claim_next_batch(limit=2)
        self.assertEqual(len(batch2), 1)
        self.assertEqual(batch2[0]["tmdb_id"], 990000010)

        # Claiming when empty should return empty list
        batch3 = self.repo.claim_next_batch(limit=2)
        self.assertEqual(len(batch3), 0)

    def test_mark_done_and_skipped(self):
        self.repo.enqueue_candidates([
            {"tmdb_id": 990000020, "content_type": "movie", "popularity": 20.0},
            {"tmdb_id": 990000021, "content_type": "tv", "popularity": 25.0},
        ])
        claimed = self.repo.claim_next_batch(limit=2)
        self.assertEqual(len(claimed), 2)

        self.repo.mark_done(990000020, "movie")
        self.repo.mark_skipped(990000021, "tv", reason="Overview too short (<20 chars)")

        with self.conn.cursor() as cur:
            cur.execute("SELECT status, skip_reason, processed_at FROM test_ingest_queue WHERE tmdb_id = 990000020")
            r1 = cur.fetchone()
            self.assertEqual(r1["status"], "done")
            self.assertIsNotNone(r1["processed_at"])

            cur.execute("SELECT status, skip_reason, processed_at FROM test_ingest_queue WHERE tmdb_id = 990000021")
            r2 = cur.fetchone()
            self.assertEqual(r2["status"], "skipped")
            self.assertEqual(r2["skip_reason"], "Overview too short (<20 chars)")
            self.assertIsNotNone(r2["processed_at"])

    def test_mark_failed_and_retry(self):
        self.repo.enqueue_candidates([
            {"tmdb_id": 990000030, "content_type": "movie", "popularity": 10.0}
        ])

        # Claim #1 (attempts becomes 1)
        claimed = self.repo.claim_next_batch(limit=1)
        self.assertEqual(claimed[0]["attempts"], 1)

        # Mark failed with max_attempts=3 -> should revert to 'pending'
        self.repo.mark_failed(990000030, "movie", error="HTTP 503", max_attempts=3)
        with self.conn.cursor() as cur:
            cur.execute("SELECT status, attempts, last_error FROM test_ingest_queue WHERE tmdb_id = 990000030")
            row = cur.fetchone()
            self.assertEqual(row["status"], "pending")
            self.assertEqual(row["last_error"], "HTTP 503")

        # Claim #2 (attempts becomes 2)
        self.repo.claim_next_batch(limit=1)
        self.repo.mark_failed(990000030, "movie", error="HTTP 503", max_attempts=3)

        # Claim #3 (attempts becomes 3)
        self.repo.claim_next_batch(limit=1)
        # Mark failed with max_attempts=3 (attempts >= 3) -> should permanently mark 'failed'
        self.repo.mark_failed(990000030, "movie", error="Max retries exceeded", max_attempts=3)
        with self.conn.cursor() as cur:
            cur.execute("SELECT status, attempts, last_error FROM test_ingest_queue WHERE tmdb_id = 990000030")
            row = cur.fetchone()
            self.assertEqual(row["status"], "failed")
            self.assertEqual(row["last_error"], "Max retries exceeded")

    def test_reset_stale_in_progress(self):
        self.repo.enqueue_candidates([
            {"tmdb_id": 990000040, "content_type": "movie", "popularity": 10.0},
            {"tmdb_id": 990000041, "content_type": "movie", "popularity": 20.0},
        ])
        self.repo.claim_next_batch(limit=2)

        # Manually backdate claimed_at of 990000040 by 45 minutes
        with self.conn.cursor() as cur:
            cur.execute("""
                UPDATE test_ingest_queue
                SET claimed_at = CURRENT_TIMESTAMP - INTERVAL '45 minutes'
                WHERE tmdb_id = 990000040
            """)
            self.conn.commit()

        # Reset stale rows older than 30 minutes
        reset_count = self.repo.reset_stale_in_progress(stale_minutes=30)
        self.assertEqual(reset_count, 1)

        with self.conn.cursor() as cur:
            cur.execute("SELECT status, claimed_at FROM test_ingest_queue WHERE tmdb_id = 990000040")
            r1 = cur.fetchone()
            self.assertEqual(r1["status"], "pending")
            self.assertIsNone(r1["claimed_at"])

            # 990000041 was recently claimed so should still be in_progress
            cur.execute("SELECT status FROM test_ingest_queue WHERE tmdb_id = 990000041")
            r2 = cur.fetchone()
            self.assertEqual(r2["status"], "in_progress")

    def test_get_status_counts(self):
        self.repo.enqueue_candidates([
            {"tmdb_id": 990000050, "content_type": "movie", "popularity": 1.0},
            {"tmdb_id": 990000051, "content_type": "movie", "popularity": 2.0},
            {"tmdb_id": 990000052, "content_type": "tv", "popularity": 3.0},
        ])
        self.repo.claim_next_batch(limit=2)
        self.repo.mark_done(990000052, "tv")

        counts = self.repo.get_status_counts()
        self.assertGreaterEqual(counts["pending"], 1)
        self.assertGreaterEqual(counts["in_progress"], 1)
        self.assertGreaterEqual(counts["done"], 1)
        self.assertIn("skipped", counts)
        self.assertIn("failed", counts)


if __name__ == "__main__":
    unittest.main()
