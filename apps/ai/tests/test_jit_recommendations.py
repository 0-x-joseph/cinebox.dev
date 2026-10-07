from __future__ import annotations

import os
import unittest
from unittest.mock import MagicMock
import psycopg
from psycopg.rows import dict_row
from fastapi.testclient import TestClient

from app.main import app
from app.api.routes.recommendations import get_repository, get_embedder
from app.pipelines.ingest_catalog import (
    NormalizedCatalogItem,
    NormalizedPerson,
)
from app.core.db import validate_test_database
from app.repositories.catalog import CatalogRepository


TEST_DB_URL = os.getenv("TEST_DB_URL", "postgresql://postgres:postgres@localhost:5432/cinebox_ai_test")


def is_postgres_available() -> bool:
    try:
        with psycopg.connect(TEST_DB_URL):
            pass
        return True
    except Exception:
        return False


class DummyEmbedder:
    """Fast dummy embedder producing normalized vectors for testing without loading torch."""
    def __init__(self, vector_dim: int = 384) -> None:
        val = 1.0 / (vector_dim ** 0.5)
        self.dummy_vector = [val] * vector_dim

    def generate_text_embeddings(self, texts: list[str]) -> list[list[float]]:
        return [list(self.dummy_vector) for _ in texts]


@unittest.skipUnless(is_postgres_available(), "PostgreSQL is not running on localhost")
class JitRecommendationsTests(unittest.TestCase):
    def setUp(self) -> None:
        validate_test_database(TEST_DB_URL)
        self.connection = psycopg.connect(TEST_DB_URL, row_factory=dict_row)
        self.connection.execute(
            "DROP TABLE IF EXISTS interactions, catalog_item_keywords, catalog_item_people, catalog_item_genres, catalog_items CASCADE"
        )
        self.repository = CatalogRepository(self.connection)
        self.repository.init_schema()
        self.dummy_embedder = DummyEmbedder()

        # Seed catalog with a few items
        # Item 1: High popularity, genre 28 (Action)
        # Item 2: Lower popularity, genre 28 (Action)
        # Item 3: Genre 35 (Comedy)
        v = self.dummy_embedder.dummy_vector
        items = [
            NormalizedCatalogItem(
                tmdb_id=101,
                content_type="movie",
                title="Action Hero 1",
                original_title="Action Hero 1",
                overview="An explosive action adventure in the city.",
                original_language="en",
                release_date="2022-01-01",
                vote_average=8.5,
                vote_count=1000,
                popularity=95.0,
                adult=False,
                poster_path="/p1.jpg",
                backdrop_path=None,
                genre_ids=[28],
                people=[
                    NormalizedPerson(person_tmdb_id=1, person_name="Director One", role_type="crew", character_name="Director")
                ],
                keywords=[],
            ),
            NormalizedCatalogItem(
                tmdb_id=102,
                content_type="movie",
                title="Action Hero 2",
                original_title="Action Hero 2",
                overview="Another action movie with high stakes.",
                original_language="en",
                release_date="2023-01-01",
                vote_average=7.0,
                vote_count=500,
                popularity=60.0,
                adult=False,
                poster_path="/p2.jpg",
                backdrop_path=None,
                genre_ids=[28],
                people=[],
                keywords=[],
            ),
            NormalizedCatalogItem(
                tmdb_id=103,
                content_type="movie",
                title="Comedy Club",
                original_title="Comedy Club",
                overview="Laughs and jokes all day long.",
                original_language="en",
                release_date="2021-05-01",
                vote_average=6.5,
                vote_count=200,
                popularity=40.0,
                adult=False,
                poster_path="/p3.jpg",
                backdrop_path=None,
                genre_ids=[35],
                people=[],
                keywords=[],
            ),
        ]
        self.repository.upsert_items(items)

        # Set text embeddings for items 101 and 102
        self.connection.execute(
            "UPDATE catalog_items SET text_embedding = %s::vector WHERE tmdb_id IN (101, 102)",
            (v,),
        )
        # Set an orthogonal or different vector for 103 so similarity is 0
        orthogonal_v = [0.0] * 384
        orthogonal_v[0] = 1.0
        self.connection.execute(
            "UPDATE catalog_items SET text_embedding = %s::vector WHERE tmdb_id = 103",
            (orthogonal_v,),
        )
        self.connection.commit()

    def tearDown(self) -> None:
        self.connection.close()

    def test_jit_embedding_and_catalog_ingestion(self) -> None:
        """A missing title with fallback overview triggers on-demand embedding and saves row."""
        missing_id = 999
        results = self.repository.recommend_by_description(
            tmdb_id=missing_id,
            content_type="movie",
            limit=5,
            offset=0,
            fallback_title="Civil War",
            fallback_overview="A journey across a dystopian future America.",
            fallback_genre_ids=[28, 18],
            fallback_poster_path="/cw.jpg",
            fallback_release_date="2024-04-12",
            embedder=self.dummy_embedder,
        )

        # Must return recommendations
        self.assertGreater(len(results), 0)

        # Missing title must have been saved in DB
        cur = self.connection.execute(
            "SELECT title, overview, text_embedding IS NOT NULL as has_vector FROM catalog_items WHERE tmdb_id = %s",
            (missing_id,),
        )
        saved = cur.fetchone()
        self.assertIsNotNone(saved)
        self.assertEqual(saved["title"], "Civil War")
        self.assertTrue(saved["has_vector"])

        # Genre associations should also be saved
        g_cur = self.connection.execute(
            "SELECT genre_id FROM catalog_item_genres WHERE catalog_tmdb_id = %s ORDER BY genre_id",
            (missing_id,),
        )
        genres = [row["genre_id"] for row in g_cur.fetchall()]
        self.assertEqual(genres, [18, 28])

    def test_overview_first_query_formulation(self) -> None:
        """Query vector is formulated from Genres and Overview without prepending Title."""
        recorded_texts = []

        class RecordingEmbedder:
            def generate_text_embeddings(self, texts: list[str]) -> list[list[float]]:
                recorded_texts.extend(texts)
                return [[0.1] * 384 for _ in texts]

        rec_embedder = RecordingEmbedder()
        self.repository.recommend_by_description(
            tmdb_id=999888,
            content_type="movie",
            limit=5,
            offset=0,
            fallback_title="Evil Title That Should Not Be In Query",
            fallback_overview="A suspenseful narrative about a remote cabin in the woods.",
            fallback_genre_ids=[27, 53],
            embedder=rec_embedder,
        )
        self.assertEqual(len(recorded_texts), 1)
        query_doc = recorded_texts[0]
        # Must include genres and overview
        self.assertIn("Genres: Horror, Thriller", query_doc)
        self.assertIn("Overview: A suspenseful narrative about a remote cabin in the woods.", query_doc)
        # Must NOT include the title token
        self.assertNotIn("Evil Title That Should Not Be In Query", query_doc)
        self.assertNotIn("Title:", query_doc)

    def test_jit_idempotent_ingest(self) -> None:
        """Calling ingest_jit_item multiple times on the same item does not crash or duplicate."""
        v = self.dummy_embedder.dummy_vector
        self.repository.ingest_jit_item(
            tmdb_id=777,
            content_type="movie",
            title="Idempotent Title",
            overview="First pass overview",
            genre_ids=[28],
            text_embedding=v,
        )
        # Re-ingest same ID
        self.repository.ingest_jit_item(
            tmdb_id=777,
            content_type="movie",
            title="Idempotent Title",
            overview="Updated overview",
            genre_ids=[28, 53],
            text_embedding=v,
        )
        cur = self.connection.execute(
            "SELECT COUNT(*) AS count FROM catalog_items WHERE tmdb_id = 777"
        )
        self.assertEqual(cur.fetchone()["count"], 1)

    def test_missing_seed_without_overview_falls_back_to_genre_popular(self) -> None:
        """When a seed is missing and no overview is provided, genre popular items backfill."""
        results = self.repository.recommend_by_description(
            tmdb_id=888,
            content_type="movie",
            limit=5,
            offset=0,
            fallback_genre_ids=[28],
            embedder=self.dummy_embedder,
        )
        self.assertGreater(len(results), 0)
        # Results should be popular items in Action (e.g. Action Hero 1)
        self.assertEqual(results[0]["tmdb_id"], 101)
        self.assertIn("Popular in Action", results[0]["reason"])
        self.assertEqual(results[0]["match_type"], "popularity")
        self.assertLess(results[0]["score"], 0.45)

    def test_missing_seed_with_short_overview_bypasses_jit_embedding(self) -> None:
        """When a seed has an overview shorter than 20 chars, it skips JIT embedding and backfills."""
        results = self.repository.recommend_by_description(
            tmdb_id=889,
            content_type="movie",
            limit=5,
            offset=0,
            fallback_title="Shorty",
            fallback_overview="Too short",  # < 20 chars
            fallback_genre_ids=[28],
            embedder=self.dummy_embedder,
        )
        self.assertGreater(len(results), 0)
        self.assertEqual(results[0]["match_type"], "popularity")
        self.assertLess(results[0]["score"], 0.45)
        # Item 889 should NOT have been persisted into catalog_items
        cur = self.connection.execute(
            "SELECT count(*) as count FROM catalog_items WHERE tmdb_id = 889"
        )
        self.assertEqual(cur.fetchone()["count"], 0)

    def test_similarity_cutoff_filters_and_backfills(self) -> None:
        """Low-similarity items (< 0.45) are not returned as semantic matches but backfilled."""
        # Item 103 has an orthogonal vector (~0.0 cosine similarity with dummy_vector)
        # Seed 101 has dummy_vector (~1.0 similarity with dummy_vector)
        results = self.repository.recommend_by_description(
            tmdb_id=101,
            content_type="movie",
            limit=3,
            offset=0,
        )
        self.assertEqual(len(results), 2)  # We have 2 other items in catalog (102 and 103)
        # Item 102 should be similarity match >= 0.45
        self.assertEqual(results[0]["tmdb_id"], 102)
        self.assertEqual(results[0]["match_type"], "similarity")
        self.assertGreaterEqual(results[0]["score"], 0.45)
        # Item 103 was backfilled due to orthogonal score, so it must be popularity with score < 0.45
        self.assertEqual(results[1]["match_type"], "popularity")
        self.assertLess(results[1]["score"], 0.45)

    def test_recommend_by_cast_missing_backfills_gracefully(self) -> None:
        """Missing title in recommend_by_cast returns genre popular items instead of empty."""
        results = self.repository.recommend_by_cast(
            tmdb_id=99999,
            content_type="movie",
            limit=2,
            fallback_genre_ids=[28],
        )
        self.assertGreater(len(results), 0)
        self.assertEqual(results[0]["tmdb_id"], 101)
        self.assertEqual(results[0]["match_type"], "popularity")
        self.assertLess(results[0]["score"], 0.45)

    def test_recommend_by_covers_missing_seeds_backfills_popular(self) -> None:
        """Seeds without poster embeddings backfill with popular catalog items."""
        seeds = [(991, "movie"), (992, "movie"), (993, "movie")]
        results = self.repository.recommend_by_covers(
            seeds=seeds,
            limit=2,
        )
        self.assertEqual(len(results), 2)
        # Top popular item in DB is 101
        self.assertEqual(results[0]["tmdb_id"], 101)
        self.assertEqual(results[0]["match_type"], "popularity")
        self.assertLess(results[0]["score"], 0.45)


class JitApiIntegrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.mock_repo = MagicMock()
        self.mock_repo.item_exists.return_value = True
        self.mock_repo.has_people.return_value = True
        self.mock_repo.has_poster_embedding.return_value = True
        self.mock_embedder = DummyEmbedder()
        app.dependency_overrides[get_repository] = lambda: self.mock_repo
        app.dependency_overrides[get_embedder] = lambda: self.mock_embedder
        self.client = TestClient(app)

    def tearDown(self) -> None:
        app.dependency_overrides.clear()

    def test_api_by_description_passes_fallback_fields(self) -> None:
        self.mock_repo.recommend_by_description.return_value = [
            {
                "tmdb_id": 101,
                "content_type": "movie",
                "title": "Action Hero 1",
                "score": 0.88,
                "reason": "Similarity: 88%",
            }
        ]

        payload = {
            "tmdb_id": 929590,
            "content_type": "movie",
            "title": "Civil War",
            "overview": "A journey across a dystopian America.",
            "genre_ids": [28, 18],
            "poster_path": "/sh7Rg8Er3tFcN9BpKIPOMvALgZd.jpg",
            "release_date": "2024-04-10",
        }
        response = self.client.post("/ai/recommend/by-description", json=payload)
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["source"], "content-based")
        self.assertEqual(len(data["results"]), 1)
        self.assertEqual(data["results"][0]["tmdb_id"], 101)

        # Verify mock received fallback fields
        self.mock_repo.recommend_by_description.assert_called_once_with(
            929590,
            "movie",
            limit=10,
            offset=0,
            fallback_title="Civil War",
            fallback_overview="A journey across a dystopian America.",
            fallback_genre_ids=[28, 18],
            fallback_poster_path="/sh7Rg8Er3tFcN9BpKIPOMvALgZd.jpg",
            fallback_release_date="2024-04-10",
            embedder=self.mock_embedder,
        )

    def test_api_by_cast_passes_fallback_genre_ids(self) -> None:
        self.mock_repo.recommend_by_cast.return_value = [
            {
                "tmdb_id": 101,
                "content_type": "movie",
                "title": "Action Hero 1",
                "score": 0.95,
                "reason": "Popular in Action",
            }
        ]

        payload = {
            "tmdb_id": 929590,
            "content_type": "movie",
            "genre_ids": [28],
        }
        response = self.client.post("/ai/recommend/by-cast", json=payload)
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(len(data["results"]), 1)

        self.mock_repo.recommend_by_cast.assert_called_once_with(
            929590,
            "movie",
            limit=10,
            offset=0,
            fallback_genre_ids=[28],
        )

    def test_api_by_cast_triggers_jit_for_missing_item(self) -> None:
        from app.api.routes.recommendations import get_jit_service

        mock_jit = MagicMock()
        app.dependency_overrides[get_jit_service] = lambda: mock_jit

        self.mock_repo.recommend_by_cast.return_value = []
        payload = {"tmdb_id": 99999, "content_type": "movie"}
        response = self.client.post("/ai/recommend/by-cast", json=payload)
        self.assertEqual(response.status_code, 200)

        mock_jit.ensure_item.assert_called_once_with(99999, "movie", require_people=True)

    def test_api_by_covers_triggers_visual_jit(self) -> None:
        from app.api.routes.recommendations import get_jit_service

        mock_jit = MagicMock()
        mock_jit._settings.jit_covers_budget_s = 1.5
        app.dependency_overrides[get_jit_service] = lambda: mock_jit

        self.mock_repo.has_poster_embedding.return_value = False
        self.mock_repo.recommend_by_covers.return_value = []

        payload = {
            "items": [
                {
                    "tmdb_id": 99999,
                    "content_type": "movie",
                    "poster_path": "/cover.jpg",
                }
            ]
        }
        response = self.client.post("/ai/recommend/by-covers", json=payload)
        self.assertEqual(response.status_code, 200)

        mock_jit.ensure_poster_embedding.assert_called_once()

