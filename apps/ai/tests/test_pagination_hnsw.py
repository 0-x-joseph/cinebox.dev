from __future__ import annotations

import unittest

import psycopg

from app.core.config import get_settings
from app.core.db import get_postgres_connection
from app.repositories.catalog import CatalogRepository


class HNSWDeepPaginationTests(unittest.TestCase):
    @classmethod
    def _seed_test_catalog(cls, connection: psycopg.Connection) -> None:
        import numpy as np
        cls.repo.init_schema()
        items = []
        base_vec = np.ones(384) / np.sqrt(384)
        base_pvec = np.ones(512) / np.sqrt(512)

        for i in range(1, 81):
            v = base_vec + (np.random.RandomState(i).randn(384) * 0.02)
            v /= np.linalg.norm(v)
            pv = base_pvec + (np.random.RandomState(i).randn(512) * 0.02)
            pv /= np.linalg.norm(pv)

            vec_str = "[" + ",".join(f"{x:.6f}" for x in v) + "]"
            pvec_str = "[" + ",".join(f"{x:.6f}" for x in pv) + "]"
            items.append((
                i, "movie", f"Test Movie {i}", f"Test Movie {i}",
                f"This is a valid long overview for test movie number {i} to satisfy filters.",
                "en", "2024-01-01", 8.0, 1000, 1000.0 - i, 0, f"/p{i}.jpg", f"/b{i}.jpg",
                vec_str, pvec_str, 1, 1
            ))

        with connection.cursor() as cur:
            cur.executemany("""
                INSERT INTO catalog_items (
                    tmdb_id, content_type, title, original_title, overview,
                    original_language, release_date, vote_average, vote_count,
                    popularity, adult, poster_path, backdrop_path,
                    text_embedding, poster_embedding, embedding_version, poster_embedding_version
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::vector, %s::vector, %s, %s)
                ON CONFLICT (tmdb_id, content_type) DO NOTHING;
            """, items)
            connection.commit()

    @classmethod
    def setUpClass(cls) -> None:
        try:
            import os

            from app.core.db import validate_test_database
            cls.settings = get_settings()
            db_url = os.getenv("TEST_DB_URL", cls.settings.database_url)
            validate_test_database(db_url)
            cls.settings.database_url = db_url
            cls.connection = get_postgres_connection(cls.settings)
            cls.repo = CatalogRepository(cls.connection)
            with cls.connection.cursor() as cur:
                cur.execute("SELECT COUNT(*) AS c FROM catalog_items WHERE text_embedding IS NOT NULL")
                if cur.fetchone()["c"] < 50:
                    cls._seed_test_catalog(cls.connection)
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

    def test_out_of_order_similarity_rows_are_sorted_descending(self) -> None:
        """Verify repository layer guarantees descending score order and 0.45 cutoff even if DB returns out-of-order rows."""
        from unittest.mock import MagicMock

        # Simulated out-of-order database rows with scores above and below cutoff
        db_rows = [
            {"tmdb_id": 1, "content_type": "movie", "title": "Film A", "poster_path": "/a.jpg", "score": 0.62},
            {"tmdb_id": 2, "content_type": "movie", "title": "Film B", "poster_path": "/b.jpg", "score": 0.88},
            {"tmdb_id": 3, "content_type": "movie", "title": "Film C", "poster_path": "/c.jpg", "score": 0.41},  # below 0.45 cutoff
            {"tmdb_id": 4, "content_type": "movie", "title": "Film D", "poster_path": "/d.jpg", "score": 0.75},
            {"tmdb_id": 5, "content_type": "movie", "title": "Film E", "poster_path": "/e.jpg", "score": 0.94},
        ]

        mock_conn = MagicMock()
        # Seed query returns vector, similarity query returns db_rows
        mock_cursor = MagicMock()
        mock_cursor.fetchone.return_value = {"text_embedding": [0.1] * 384, "title": "Seed"}
        mock_cursor.fetchall.return_value = db_rows
        mock_conn.execute.return_value = mock_cursor

        repo = CatalogRepository(mock_conn)

        # 1. Test recommend_by_description: must filter 0.41 and re-sort descending
        results = repo.recommend_by_description(tmdb_id=999, content_type="movie", limit=4)
        scores = [r["score"] for r in results if r["match_type"] == "similarity"]
        self.assertEqual(scores, [0.94, 0.88, 0.75, 0.62], "Scores were not sorted descending!")
        self.assertTrue(all(s >= 0.45 for s in scores), "Score below 0.45 cutoff was not filtered!")

        # 2. Test search_by_text: must re-sort out-of-order raw rows descending
        text_db_rows = [
            {"tmdb_id": 1, "content_type": "movie", "title": "A", "poster_path": "/a.jpg", "text_document": "doc A", "score": 0.55},
            {"tmdb_id": 2, "content_type": "movie", "title": "B", "poster_path": "/b.jpg", "text_document": "doc B", "score": 0.91},
            {"tmdb_id": 3, "content_type": "movie", "title": "C", "poster_path": "/c.jpg", "text_document": "doc C", "score": 0.73},
        ]
        mock_cursor.fetchall.return_value = text_db_rows
        text_results = repo.search_by_text(query_embedding=[0.1] * 384, limit=3)
        text_scores = [r["score"] for r in text_results]
        self.assertEqual(text_scores, [0.91, 0.73, 0.55], "search_by_text did not sort descending!")

    def test_live_results_strictly_monotonic_descending(self) -> None:
        """Verify live HNSW query results are strictly monotonic descending across pages 1 to 3."""
        with self.connection.cursor() as cur:
            cur.execute("SELECT tmdb_id, content_type FROM catalog_items WHERE text_embedding IS NOT NULL LIMIT 1;")
            seed = cur.fetchone()

        sid, ctype = seed["tmdb_id"], seed["content_type"]
        for page_idx in range(3):
            results = self.repo.recommend_by_description(sid, ctype, limit=10, offset=page_idx * 10)
            similarity_scores = [r["score"] for r in results if r.get("match_type") == "similarity"]
            for i in range(len(similarity_scores) - 1):
                self.assertGreaterEqual(
                    similarity_scores[i],
                    similarity_scores[i + 1],
                    f"Page {page_idx + 1} scores not descending: {similarity_scores[i]} < {similarity_scores[i + 1]}"
                )


if __name__ == "__main__":
    unittest.main()

