from __future__ import annotations

import unittest
import psycopg

from app.core.config import get_settings
from app.core.db import get_postgres_connection
from app.repositories.catalog import CatalogRepository


class HNSWDeepPaginationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        try:
            cls.settings = get_settings()
            cls.connection = get_postgres_connection(cls.settings)
            cls.repo = CatalogRepository(cls.connection)
            with cls.connection.cursor() as cur:
                cur.execute("SELECT COUNT(*) AS c FROM catalog_items WHERE text_embedding IS NOT NULL")
                if cur.fetchone()["c"] < 50:
                    cls.connection.close()
                    cls.connection = None
        except Exception:
            cls.connection = None

    @classmethod
    def tearDownClass(cls) -> None:
        if cls.connection is not None:
            cls.connection.close()

    def setUp(self) -> None:
        if self.connection is None:
            self.skipTest("Live PostgreSQL database with catalog data is not available.")

    def test_by_description_pagination_no_duplicates_across_pages(self) -> None:
        """Verify pages 1 to 5 have correct page sizes and no duplicate keys."""
        with self.connection.cursor() as cur:
            cur.execute("SELECT tmdb_id, content_type FROM catalog_items WHERE text_embedding IS NOT NULL ORDER BY popularity DESC LIMIT 2;")
            seeds = cur.fetchall()

        for seed in seeds:
            sid, ctype = seed["tmdb_id"], seed["content_type"]
            seen_keys: set[tuple[int, str]] = set()
            for page_idx in range(5):
                offset = page_idx * 10
                page = self.repo.recommend_by_description(sid, ctype, limit=10, offset=offset)
                self.assertEqual(len(page), 10, f"Page {page_idx + 1} size was {len(page)}, expected 10")
                for item in page:
                    key = (item["tmdb_id"], item["content_type"])
                    self.assertNotIn(key, seen_keys, f"Duplicate item {key} found on page {page_idx + 1}")
                    seen_keys.add(key)
            self.assertEqual(len(seen_keys), 50)

    def test_by_description_overview_length_filter_respected(self) -> None:
        """Verify all returned items in pagination satisfy overview length filter (>= 20 chars)."""
        with self.connection.cursor() as cur:
            cur.execute("SELECT tmdb_id, content_type FROM catalog_items WHERE text_embedding IS NOT NULL LIMIT 1;")
            seed = cur.fetchone()

        items = self.repo.recommend_by_description(seed["tmdb_id"], seed["content_type"], limit=20, offset=0)
        item_keys = [(r["tmdb_id"], r["content_type"]) for r in items]
        with self.connection.cursor() as cur:
            for tid, ctype in item_keys:
                cur.execute("SELECT overview FROM catalog_items WHERE tmdb_id = %s AND content_type = %s", (tid, ctype))
                row = cur.fetchone()
                self.assertIsNotNone(row["overview"])
                self.assertGreaterEqual(len(row["overview"].strip()), 20)

    def test_by_covers_pagination_no_duplicates(self) -> None:
        """Verify cover recommendations across pages 1 to 5 contain no duplicate keys."""
        with self.connection.cursor() as cur:
            cur.execute("SELECT tmdb_id, content_type FROM catalog_items WHERE poster_embedding IS NOT NULL LIMIT 2;")
            seeds = [(r["tmdb_id"], r["content_type"]) for r in cur.fetchall()]

        seen_keys: set[tuple[int, str]] = set()
        for page_idx in range(5):
            offset = page_idx * 10
            page = self.repo.recommend_by_covers(seeds, limit=10, offset=offset)
            self.assertEqual(len(page), 10)
            for item in page:
                key = (item["tmdb_id"], item["content_type"])
                self.assertNotIn(key, seen_keys, f"Duplicate cover art {key} on page {page_idx + 1}")
                seen_keys.add(key)
        self.assertEqual(len(seen_keys), 50)

    def test_by_profile_pagination_with_exclusions(self) -> None:
        """Verify profile recommendations pagination strictly honors exclusion lists."""
        with self.connection.cursor() as cur:
            cur.execute("SELECT tmdb_id, content_type FROM catalog_items LIMIT 25;")
            exclusions = {(r["tmdb_id"], r["content_type"]) for r in cur.fetchall()}

        interactions = [{"tmdb_id": 550, "content_type": "movie", "weight": 3.0}]
        seen_keys: set[tuple[int, str]] = set()
        for page_idx in range(5):
            page = self.repo.recommend_by_profile_embedding(
                interactions,
                exclude_keys=exclusions,
                limit=10,
                offset=page_idx * 10,
            )
            for item in page:
                key = (item["tmdb_id"], item["content_type"])
                self.assertNotIn(key, exclusions, f"Excluded key {key} was returned in recommendations!")
                self.assertNotIn(key, seen_keys, f"Duplicate key {key} across pages!")
                seen_keys.add(key)


if __name__ == "__main__":
    unittest.main()
