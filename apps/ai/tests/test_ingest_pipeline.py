from __future__ import annotations

import unittest

from app.pipelines.ingest_catalog import CatalogIngestionPipeline


class FakeTMDBClient:
    def __init__(self) -> None:
        self.paths: list[str] = []

    async def get_json(self, path: str, *, params: dict[str, object] | None = None) -> dict[str, object]:
        self.paths.append(path)

        if path == "/movie/popular":
            return {"results": [{"id": 550}]}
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
            }
        if path == "/movie/550/credits":
            return {
                "crew": [{"id": 7467, "name": "David Fincher", "job": "Director"}],
                "cast": [{"id": 819, "name": "Edward Norton", "character": "Narrator", "order": 0}],
            }
        if path == "/movie/550/keywords":
            return {"keywords": [{"id": 825, "name": "support group"}]}

        raise AssertionError(f"Unexpected TMDB path: {path}")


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
            ["/movie/popular", "/movie/550", "/movie/550/credits", "/movie/550/keywords"],
        )

    async def test_ingest_popular_rejects_unsupported_content_type(self) -> None:
        client = FakeTMDBClient()
        pipeline = CatalogIngestionPipeline(client)  # type: ignore[arg-type]

        with self.assertRaises(ValueError):
            await pipeline.ingest_popular(content_type="anime")


if __name__ == "__main__":
    unittest.main()
