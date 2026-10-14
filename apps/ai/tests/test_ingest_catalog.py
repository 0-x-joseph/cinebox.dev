from __future__ import annotations

import unittest

from app.pipelines.ingest_catalog import normalize_catalog_item


class NormalizeCatalogItemTests(unittest.TestCase):
    def test_normalize_movie_payload(self) -> None:
        item = normalize_catalog_item(
            content_type="movie",
            details={
                "id": 550,
                "title": "Fight Club",
                "original_title": "Fight Club",
                "overview": "An insomniac meets a soap maker.",
                "original_language": "en",
                "release_date": "1999-10-15",
                "vote_average": 8.4,
                "vote_count": 28000,
                "popularity": 61.2,
                "adult": False,
                "poster_path": "/poster.jpg",
                "backdrop_path": "/backdrop.jpg",
                "genres": [{"id": 18}, {"id": 53}],
            },
            credits={
                "crew": [
                    {"id": 7467, "name": "David Fincher", "job": "Director"},
                    {"id": 7470, "name": "Jim Uhls", "job": "Writer"},
                ],
                "cast": [
                    {"id": 819, "name": "Edward Norton", "character": "Narrator", "order": 0},
                    {"id": 287, "name": "Brad Pitt", "character": "Tyler Durden", "order": 1},
                ],
            },
            keywords={
                "keywords": [
                    {"id": 825, "name": "support group"},
                    {"id": 9837, "name": "dual identity"},
                ]
            },
        )

        self.assertEqual(item.tmdb_id, 550)
        self.assertEqual(item.content_type, "movie")
        self.assertEqual(item.title, "Fight Club")
        self.assertEqual(item.genre_ids, [18, 53])
        self.assertEqual([person.role_type for person in item.people], ["director", "writer", "cast", "cast"])
        self.assertEqual([keyword.keyword_name for keyword in item.keywords], ["support group", "dual identity"])

    def test_normalize_tv_payload_uses_name_fields(self) -> None:
        item = normalize_catalog_item(
            content_type="tv",
            details={
                "id": 1399,
                "name": "Game of Thrones",
                "original_name": "Game of Thrones",
                "overview": "Nine noble families fight for control.",
                "original_language": "en",
                "first_air_date": "2011-04-17",
                "vote_average": 8.5,
                "vote_count": 24000,
                "popularity": 322.0,
                "poster_path": "/poster.jpg",
                "backdrop_path": "/backdrop.jpg",
                "genre_ids": [10765, 18],
            },
            credits={"crew": [], "cast": []},
            keywords={
                "results": [
                    {"id": 1462, "name": "kingdom"},
                ]
            },
        )

        self.assertEqual(item.title, "Game of Thrones")
        self.assertEqual(item.original_title, "Game of Thrones")
        self.assertEqual(item.release_date, "2011-04-17")
        self.assertEqual(item.genre_ids, [10765, 18])
        self.assertEqual([keyword.keyword_name for keyword in item.keywords], ["kingdom"])

    def test_normalize_people_deduplicates_same_role_rows(self) -> None:
        item = normalize_catalog_item(
            content_type="movie",
            details={
                "id": 10,
                "title": "Sample",
                "original_title": "Sample",
                "overview": "",
                "genres": [],
            },
            credits={
                "crew": [
                    {"id": 1, "name": "Writer One", "job": "Writer"},
                    {"id": 1, "name": "Writer One", "job": "Screenplay"},
                ],
                "cast": [],
            },
            keywords={"keywords": []},
        )

        self.assertEqual(len(item.people), 1)
        self.assertEqual(item.people[0].role_type, "writer")

    def test_normalize_people_respects_cast_limit(self) -> None:
        cast_list = [
            {"id": i, "name": f"Actor {i}", "character": f"Char {i}", "order": i}
            for i in range(25)
        ]
        # Default limit is 15
        item_default = normalize_catalog_item(
            content_type="movie",
            details={"id": 1, "title": "Movie", "original_title": "Movie", "overview": "Test movie overview."},
            credits={"crew": [], "cast": cast_list},
            keywords={},
        )
        cast_people_default = [p for p in item_default.people if p.role_type == "cast"]
        self.assertEqual(len(cast_people_default), 15)

        # Custom limit 5
        item_custom = normalize_catalog_item(
            content_type="movie",
            details={"id": 1, "title": "Movie", "original_title": "Movie", "overview": "Test movie overview."},
            credits={"crew": [], "cast": cast_list},
            keywords={},
            cast_limit=5,
        )
        cast_people_custom = [p for p in item_custom.people if p.role_type == "cast"]
        self.assertEqual(len(cast_people_custom), 5)


class QualityGateTests(unittest.TestCase):
    def test_adult_content_rejected(self) -> None:
        from app.pipelines.ingest_catalog import (
            IngestQualityGateError,
            validate_item_quality,
        )

        with self.assertRaises(IngestQualityGateError) as ctx:
            validate_item_quality(
                {"id": 1, "title": "Adult Title", "overview": "A valid and long overview text for the movie", "adult": True},
                content_type="movie",
            )
        self.assertIn("Adult", str(ctx.exception))

    def test_missing_title_rejected(self) -> None:
        from app.pipelines.ingest_catalog import (
            IngestQualityGateError,
            validate_item_quality,
        )

        with self.assertRaises(IngestQualityGateError) as ctx:
            validate_item_quality(
                {"id": 1, "title": "   ", "overview": "A valid and long overview text for the movie", "adult": False},
                content_type="movie",
            )
        self.assertIn("Missing title", str(ctx.exception))

    def test_short_overview_rejected(self) -> None:
        from app.pipelines.ingest_catalog import (
            IngestQualityGateError,
            validate_item_quality,
        )

        with self.assertRaises(IngestQualityGateError) as ctx:
            validate_item_quality(
                {"id": 1, "title": "Valid Title", "overview": "Too short", "adult": False},
                content_type="movie",
            )
        self.assertIn("20 characters", str(ctx.exception))

    def test_valid_item_passes(self) -> None:
        from app.pipelines.ingest_catalog import validate_item_quality

        # Should not raise
        validate_item_quality(
            {
                "id": 1,
                "title": "A Great Movie",
                "overview": "This is a detailed overview that is comfortably above twenty characters.",
                "adult": False,
            },
            content_type="movie",
        )


class FetchSingleItemTests(unittest.IsolatedAsyncioTestCase):
    async def test_fetch_single_item_success(self) -> None:
        from unittest.mock import AsyncMock

        from app.pipelines.ingest_catalog import CatalogIngestionPipeline

        mock_tmdb = AsyncMock()
        mock_tmdb.get_json.return_value = {
            "id": 42,
            "title": "Hitchhiker",
            "original_title": "Hitchhiker",
            "overview": "Don't panic! Always know where your towel is at all times.",
            "adult": False,
            "credits": {"crew": [], "cast": []},
            "keywords": {"keywords": []},
        }

        pipeline = CatalogIngestionPipeline(mock_tmdb)
        item = await pipeline.fetch_single_item(
            content_type="movie",
            tmdb_id=42,
            language="en-US",
            apply_quality_gate=True,
        )

        self.assertEqual(item.tmdb_id, 42)
        self.assertEqual(item.title, "Hitchhiker")
        mock_tmdb.get_json.assert_awaited_once_with(
            "/movie/42",
            params={"language": "en-US", "append_to_response": "credits,keywords"},
        )

    async def test_fetch_single_item_quality_gate_failure(self) -> None:
        from unittest.mock import AsyncMock

        from app.pipelines.ingest_catalog import (
            CatalogIngestionPipeline,
            IngestQualityGateError,
        )

        mock_tmdb = AsyncMock()
        mock_tmdb.get_json.return_value = {
            "id": 42,
            "title": "Hitchhiker",
            "overview": "Too short",
            "adult": False,
        }

        pipeline = CatalogIngestionPipeline(mock_tmdb)
        with self.assertRaises(IngestQualityGateError):
            await pipeline.fetch_single_item(
                content_type="movie",
                tmdb_id=42,
                apply_quality_gate=True,
            )


if __name__ == "__main__":
    unittest.main()
