from __future__ import annotations

import unittest

from app.pipelines.ingest_catalog import (
    CatalogIngestionPipeline,
    IngestQualityGateError,
)


class FakeTMDBClient:
    def __init__(self) -> None:
        self.paths: list[str] = []
        self.requests: list[tuple[str, dict[str, object] | None]] = []

    def _resolve(self, path: str) -> dict[str, object]:
        if path == "/movie/popular":
            return {"results": [{"id": 550}]}
        if path == "/tv/top_rated":
            return {"results": [{"id": 1399}]}
        if path == "/movie/550":
            return {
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
                "genre_ids": [18, 53],
                "credits": {
                    "crew": [{"id": 7467, "name": "David Fincher", "job": "Director"}],
                    "cast": [{"id": 819, "name": "Edward Norton", "character": "Narrator", "order": 0}],
                },
                "keywords": {"keywords": [{"id": 825, "name": "support group"}]},
            }
        if path == "/movie/999":
            return {
                "id": 999,
                "title": "Incomplete Movie",
                "original_title": "Incomplete Movie",
                "overview": "Too short",
                "adult": False,
                "credits": {"crew": [], "cast": []},
                "keywords": {"keywords": []},
            }
        if path == "/tv/1399":
            return {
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
                "credits": {"crew": [], "cast": []},
                "keywords": {"results": [{"id": 1462, "name": "kingdom"}]},
            }

        raise AssertionError(f"Unexpected TMDB path: {path}")

    async def get_json(self, path: str, *, params: dict[str, object] | None = None) -> dict[str, object]:
        self.paths.append(path)
        self.requests.append((path, params))
        return self._resolve(path)

    def get_json_sync(self, path: str, *, params: dict[str, object] | None = None, max_retries: int = 2) -> dict[str, object]:
        self.paths.append(path)
        self.requests.append((path, params))
        return self._resolve(path)


class CatalogIngestionPipelineTests(unittest.IsolatedAsyncioTestCase):
    async def test_ingest_popular_fetches_and_normalizes_items(self) -> None:
        client = FakeTMDBClient()
        pipeline = CatalogIngestionPipeline(client)  # type: ignore[arg-type]

        items = await pipeline.ingest_popular(content_type="movie", page=1, language="en-US")

        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].tmdb_id, 550)
        self.assertEqual(items[0].title, "Fight Club")
        self.assertEqual(
            client.paths,
            ["/movie/popular", "/movie/550"],
        )
        self.assertEqual(
            client.requests[1],
            (
                "/movie/550",
                {"language": "en-US", "append_to_response": "credits,keywords"},
            ),
        )

    async def test_ingest_popular_rejects_unsupported_content_type(self) -> None:
        client = FakeTMDBClient()
        pipeline = CatalogIngestionPipeline(client)  # type: ignore[arg-type]

        with self.assertRaises(ValueError):
            await pipeline.ingest_popular(content_type="anime")

    async def test_ingest_source_fetches_named_source(self) -> None:
        client = FakeTMDBClient()
        pipeline = CatalogIngestionPipeline(client)  # type: ignore[arg-type]

        items = await pipeline.ingest_source("tv_top_rated", page=2, language="en-US")

        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].content_type, "tv")
        self.assertEqual(items[0].tmdb_id, 1399)
        self.assertEqual(client.requests[0], ("/tv/top_rated", {"page": 2, "language": "en-US"}))

    async def test_ingest_sources_deduplicates_across_sources(self) -> None:
        client = FakeTMDBClient()
        pipeline = CatalogIngestionPipeline(client)  # type: ignore[arg-type]

        items = await pipeline.ingest_sources(
            source_names=["movie_popular", "movie_popular"],
            start_page=1,
            pages=1,
            language="en-US",
        )

        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].tmdb_id, 550)

    async def test_ingest_sources_rejects_bad_pagination(self) -> None:
        client = FakeTMDBClient()
        pipeline = CatalogIngestionPipeline(client)  # type: ignore[arg-type]

        with self.assertRaises(ValueError):
            await pipeline.ingest_sources(start_page=0)

    def test_fetch_single_item_sync_success(self) -> None:
        client = FakeTMDBClient()
        pipeline = CatalogIngestionPipeline(client)  # type: ignore[arg-type]

        item = pipeline.fetch_single_item_sync(content_type="movie", tmdb_id=550)

        self.assertEqual(item.tmdb_id, 550)
        self.assertEqual(item.title, "Fight Club")
        self.assertEqual(len(item.people), 2)
        self.assertEqual(item.people[0].person_name, "David Fincher")
        self.assertEqual(item.people[0].role_type, "director")
        self.assertEqual(item.people[1].person_name, "Edward Norton")
        self.assertEqual(item.people[1].role_type, "cast")
        self.assertEqual(
            client.requests,
            [("/movie/550", {"language": "en-US", "append_to_response": "credits,keywords"})],
        )

    def test_fetch_single_item_sync_tv(self) -> None:
        client = FakeTMDBClient()
        pipeline = CatalogIngestionPipeline(client)  # type: ignore[arg-type]

        item = pipeline.fetch_single_item_sync(content_type="tv", tmdb_id=1399)

        self.assertEqual(item.tmdb_id, 1399)
        self.assertEqual(item.title, "Game of Thrones")
        self.assertEqual(item.content_type, "tv")

    def test_fetch_single_item_sync_quality_gate(self) -> None:
        client = FakeTMDBClient()
        pipeline = CatalogIngestionPipeline(client)  # type: ignore[arg-type]

        # Without quality gate: passes
        item = pipeline.fetch_single_item_sync(content_type="movie", tmdb_id=999, apply_quality_gate=False)
        self.assertEqual(item.tmdb_id, 999)

        # With quality gate: raises IngestQualityGateError due to overview < 20 chars
        with self.assertRaises(IngestQualityGateError):
            pipeline.fetch_single_item_sync(content_type="movie", tmdb_id=999, apply_quality_gate=True)


if __name__ == "__main__":
    unittest.main()
