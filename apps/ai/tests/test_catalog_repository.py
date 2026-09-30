from __future__ import annotations

import os
import psycopg
from psycopg.rows import dict_row
import unittest

from app.pipelines.ingest_catalog import (
    NormalizedCatalogItem,
    NormalizedKeyword,
    NormalizedPerson,
)
from app.core.db import validate_test_database
from app.repositories.catalog import CatalogRepository


TEST_DB_URL = os.getenv("TEST_DB_URL", "postgresql://postgres:postgres@localhost:5432/cinebox_ai_test")

def is_postgres_available():
    try:
        with psycopg.connect(TEST_DB_URL):
            pass
        return True
    except Exception:
        return False


@unittest.skipUnless(is_postgres_available(), "PostgreSQL is not running on localhost")
class CatalogRepositoryTests(unittest.TestCase):
    def setUp(self) -> None:
        validate_test_database(TEST_DB_URL)
        self.connection = psycopg.connect(TEST_DB_URL, row_factory=dict_row)
        self.connection.execute("DROP TABLE IF EXISTS interactions, catalog_item_keywords, catalog_item_people, catalog_item_genres, catalog_items CASCADE")
        self.repository = CatalogRepository(self.connection)
        self.repository.init_schema()

    def tearDown(self) -> None:
        self.connection.close()

    def test_upsert_items_persists_catalog_rows(self) -> None:
        item = NormalizedCatalogItem(
            tmdb_id=550,
            content_type="movie",
            title="Fight Club",
            original_title="Fight Club",
            overview="An insomniac meets a soap maker.",
            original_language="en",
            release_date="1999-10-15",
            vote_average=8.4,
            vote_count=28000,
            popularity=61.2,
            adult=False,
            poster_path="/poster.jpg",
            backdrop_path="/backdrop.jpg",
            genre_ids=[18, 53],
            people=[
                NormalizedPerson(
                    person_tmdb_id=7467,
                    person_name="David Fincher",
                    role_type="director",
                ),
                NormalizedPerson(
                    person_tmdb_id=819,
                    person_name="Edward Norton",
                    role_type="cast",
                    character_name="Narrator",
                    credit_order=0,
                ),
            ],
            keywords=[
                NormalizedKeyword(keyword_tmdb_id=825, keyword_name="support group"),
            ],
        )

        written = self.repository.upsert_items([item])

        self.assertEqual(written, 1)
        self.assertEqual(self.repository.count_items(), 1)

        genre_count = self.connection.execute(
            "SELECT COUNT(*) AS count FROM catalog_item_genres"
        ).fetchone()["count"]
        people_count = self.connection.execute(
            "SELECT COUNT(*) AS count FROM catalog_item_people"
        ).fetchone()["count"]
        keyword_count = self.connection.execute(
            "SELECT COUNT(*) AS count FROM catalog_item_keywords"
        ).fetchone()["count"]

        self.assertEqual(genre_count, 2)
        self.assertEqual(people_count, 2)
        self.assertEqual(keyword_count, 1)

    def test_upsert_items_replaces_related_rows(self) -> None:
        first = NormalizedCatalogItem(
            tmdb_id=550,
            content_type="movie",
            title="Fight Club",
            original_title="Fight Club",
            overview="Original overview",
            original_language="en",
            release_date="1999-10-15",
            vote_average=8.4,
            vote_count=28000,
            popularity=61.2,
            adult=False,
            poster_path="/poster.jpg",
            backdrop_path="/backdrop.jpg",
            genre_ids=[18],
            people=[],
            keywords=[],
        )
        second = NormalizedCatalogItem(
            tmdb_id=550,
            content_type="movie",
            title="Fight Club",
            original_title="Fight Club",
            overview="Updated overview",
            original_language="en",
            release_date="1999-10-15",
            vote_average=8.5,
            vote_count=28010,
            popularity=70.0,
            adult=False,
            poster_path="/poster2.jpg",
            backdrop_path="/backdrop2.jpg",
            genre_ids=[18, 53],
            people=[
                NormalizedPerson(
                    person_tmdb_id=287,
                    person_name="Brad Pitt",
                    role_type="cast",
                    character_name="Tyler Durden",
                    credit_order=1,
                )
            ],
            keywords=[
                NormalizedKeyword(keyword_tmdb_id=9837, keyword_name="dual identity"),
            ],
        )

        self.repository.upsert_items([first])
        self.repository.upsert_items([second])

        row = self.connection.execute(
            "SELECT overview, poster_path FROM catalog_items WHERE tmdb_id = 550 AND content_type = 'movie'"
        ).fetchone()
        genre_count = self.connection.execute(
            "SELECT COUNT(*) AS count FROM catalog_item_genres WHERE catalog_tmdb_id = 550 AND content_type = 'movie'"
        ).fetchone()["count"]
        people_count = self.connection.execute(
            "SELECT COUNT(*) AS count FROM catalog_item_people WHERE catalog_tmdb_id = 550 AND content_type = 'movie'"
        ).fetchone()["count"]
        keyword_count = self.connection.execute(
            "SELECT COUNT(*) AS count FROM catalog_item_keywords WHERE catalog_tmdb_id = 550 AND content_type = 'movie'"
        ).fetchone()["count"]

        self.assertEqual(row["overview"], "Updated overview")
        self.assertEqual(row["poster_path"], "/poster2.jpg")
        self.assertEqual(genre_count, 2)
        self.assertEqual(people_count, 1)
        self.assertEqual(keyword_count, 1)

    def test_recommend_by_description(self) -> None:
        item1 = NormalizedCatalogItem(tmdb_id=1, content_type="movie", title="Movie 1", original_title="Movie 1", overview="", original_language="en", release_date=None, vote_average=0, vote_count=0, popularity=0, adult=False, poster_path=None, backdrop_path=None, genre_ids=[], people=[], keywords=[])
        item2 = NormalizedCatalogItem(tmdb_id=2, content_type="movie", title="Movie 2", original_title="Movie 2", overview="", original_language="en", release_date=None, vote_average=0, vote_count=0, popularity=0, adult=False, poster_path=None, backdrop_path=None, genre_ids=[], people=[], keywords=[])
        
        self.repository.upsert_items([item1, item2])
        # Vector size needs to be 384 to match schema
        v1 = [0.1] * 384
        v2 = [0.11] * 384
        self.repository.update_item_embeddings(1, "movie", "doc 1", v1, 1)
        self.repository.update_item_embeddings(2, "movie", "doc 2", v2, 1)
        
        results = self.repository.recommend_by_description(1, "movie", limit=5)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["tmdb_id"], 2)

    def test_recommend_by_cast(self) -> None:
        item1 = NormalizedCatalogItem(tmdb_id=1, content_type="movie", title="Movie 1", original_title="Movie 1", overview="", original_language="en", release_date=None, vote_average=0, vote_count=0, popularity=0, adult=False, poster_path=None, backdrop_path=None, genre_ids=[], people=[NormalizedPerson(10, "Person A", "crew")], keywords=[])
        item2 = NormalizedCatalogItem(tmdb_id=2, content_type="movie", title="Movie 2", original_title="Movie 2", overview="", original_language="en", release_date=None, vote_average=0, vote_count=0, popularity=0, adult=False, poster_path=None, backdrop_path=None, genre_ids=[], people=[NormalizedPerson(10, "Person A", "crew")], keywords=[])
        
        self.repository.upsert_items([item1, item2])
        
        results = self.repository.recommend_by_cast(1, "movie", limit=5)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["tmdb_id"], 2)

    def test_recommend_by_covers(self) -> None:
        items = [
            NormalizedCatalogItem(tmdb_id=1, content_type="movie", title="Movie 1", original_title="Movie 1", overview="", original_language="en", release_date=None, vote_average=0, vote_count=0, popularity=0, adult=False, poster_path="/p1.jpg", backdrop_path=None, genre_ids=[], people=[], keywords=[]),
            NormalizedCatalogItem(tmdb_id=2, content_type="movie", title="Movie 2", original_title="Movie 2", overview="", original_language="en", release_date=None, vote_average=0, vote_count=0, popularity=0, adult=False, poster_path="/p2.jpg", backdrop_path=None, genre_ids=[], people=[], keywords=[]),
            NormalizedCatalogItem(tmdb_id=3, content_type="movie", title="Movie 3", original_title="Movie 3", overview="", original_language="en", release_date=None, vote_average=0, vote_count=0, popularity=0, adult=False, poster_path="/p3.jpg", backdrop_path=None, genre_ids=[], people=[], keywords=[]),
            NormalizedCatalogItem(tmdb_id=4, content_type="movie", title="Movie 4", original_title="Movie 4", overview="", original_language="en", release_date=None, vote_average=0, vote_count=0, popularity=0, adult=False, poster_path="/p4.jpg", backdrop_path=None, genre_ids=[], people=[], keywords=[]),
        ]
        self.repository.upsert_items(items)
        
        # 512 dimensions for CLIP vector
        self.repository.update_item_poster_embedding(1, "movie", [0.1] * 512)
        self.repository.update_item_poster_embedding(2, "movie", [0.2] * 512)
        self.repository.update_item_poster_embedding(3, "movie", [0.3] * 512)
        self.repository.update_item_poster_embedding(4, "movie", [0.2] * 512)  # Will be very close to the avg of (0.1, 0.2, 0.3)
        
        results = self.repository.recommend_by_covers([(1, "movie"), (2, "movie"), (3, "movie")], limit=5)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["tmdb_id"], 4)

    def test_poster_embedding_status_is_versioned_and_retryable(self) -> None:
        self.connection.execute(
            """
            INSERT INTO catalog_items (
                tmdb_id, content_type, title, original_title, overview, adult, poster_path
            ) VALUES (99, 'tv', 'Poster Test', 'Poster Test', '', 0, '/poster.jpg')
            """
        )
        self.connection.commit()

        pending = self.repository.get_items_missing_poster_embeddings(version=2)
        self.assertTrue(any(row["tmdb_id"] == 99 for row in pending))

        self.repository.mark_poster_embedding_failed(99, "tv", "temporary failure")
        pending_after_failure = self.repository.get_items_missing_poster_embeddings(version=2)
        self.assertFalse(any(row["tmdb_id"] == 99 for row in pending_after_failure))

        self.repository.update_item_poster_embedding(99, "tv", [0.1] * 512, version=2)
        row = self.connection.execute(
            """
            SELECT poster_embedding_version, poster_embedding_error
            FROM catalog_items
            WHERE tmdb_id = 99 AND content_type = 'tv'
            """
        ).fetchone()
        self.assertEqual(row["poster_embedding_version"], 2)
        self.assertIsNone(row["poster_embedding_error"])

    def test_search_by_text(self) -> None:
        items = [
            NormalizedCatalogItem(tmdb_id=1, content_type="movie", title="Movie 1", original_title="Movie 1", overview="", original_language="en", release_date=None, vote_average=0, vote_count=0, popularity=0, adult=False, poster_path=None, backdrop_path=None, genre_ids=[], people=[], keywords=[]),
        ]
        self.repository.upsert_items(items)
        
        # 384 dimensions for text vector
        self.repository.update_item_embeddings(1, "movie", "Text document 1", [0.1] * 384, 1)
        
        results = self.repository.search_by_text([0.1] * 384, limit=5)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["tmdb_id"], 1)
        self.assertEqual(results[0]["text_document"], "Text document 1")


if __name__ == "__main__":
    unittest.main()
