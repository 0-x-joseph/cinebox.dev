from __future__ import annotations

import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from scripts.run_ingest import parse_args, run_queue_ingest
from app.pipelines.ingest_catalog import IngestQualityGateError, NormalizedCatalogItem
from app.core.tmdb import TMDBNotFoundError, TMDBRateLimitError


class RunIngestCLITests(unittest.TestCase):
    def test_parse_args_queue_mode(self) -> None:
        with patch("sys.argv", [
            "run_ingest.py",
            "--queue",
            "--limit", "1000",
            "--concurrency", "8",
            "--batch-size", "200",
            "--cast-limit", "10",
            "--stale-minutes", "15",
        ]):
            args = parse_args()
            self.assertTrue(args.queue)
            self.assertEqual(args.limit, 1000)
            self.assertEqual(args.concurrency, 8)
            self.assertEqual(args.batch_size, 200)
            self.assertEqual(args.cast_limit, 10)
            self.assertEqual(args.stale_minutes, 15)

    def test_parse_args_crawl_mode_defaults(self) -> None:
        with patch("sys.argv", ["run_ingest.py"]):
            args = parse_args()
            self.assertFalse(args.queue)
            self.assertIsNone(args.limit)
            self.assertEqual(args.concurrency, 12)
            self.assertEqual(args.batch_size, 500)


class RunQueueIngestTests(unittest.IsolatedAsyncioTestCase):
    @patch("scripts.run_ingest.CatalogRepository")
    @patch("scripts.run_ingest.IngestQueueRepository")
    @patch("scripts.run_ingest.CatalogIngestionPipeline")
    @patch("scripts.run_ingest.TMDBClient")
    @patch("scripts.run_ingest.get_postgres_connection")
    @patch("scripts.run_ingest.get_settings")
    async def test_run_queue_ingest_lifecycle(
        self,
        mock_get_settings: MagicMock,
        mock_get_conn: MagicMock,
        mock_tmdb_cls: MagicMock,
        mock_pipeline_cls: MagicMock,
        mock_queue_repo_cls: MagicMock,
        mock_catalog_repo_cls: MagicMock,
    ) -> None:
        mock_conn = MagicMock()
        mock_get_conn.return_value = mock_conn

        mock_queue_repo = MagicMock()
        mock_queue_repo_cls.return_value = mock_queue_repo
        mock_queue_repo.reset_stale_in_progress.return_value = 2
        mock_queue_repo.get_status_counts.return_value = {
            "pending": 0, "in_progress": 0, "done": 1, "skipped": 2, "failed": 1
        }

        # Provide a batch of 4 items:
        # 1: success, 2: quality gate skip, 3: 404 skip, 4: error fail
        mock_queue_repo.claim_next_batch.side_effect = [
            [
                {"tmdb_id": 101, "content_type": "movie"},
                {"tmdb_id": 102, "content_type": "movie"},
                {"tmdb_id": 103, "content_type": "tv"},
                {"tmdb_id": 104, "content_type": "movie"},
            ],
            [],  # empty next batch
        ]

        mock_pipeline = MagicMock()
        mock_pipeline_cls.return_value = mock_pipeline

        sample_item = NormalizedCatalogItem(
            tmdb_id=101,
            content_type="movie",
            title="Item 101",
            original_title="Item 101",
            overview="Valid overview for item 101.",
            original_language="en",
            release_date="2020-01-01",
            vote_average=7.5,
            vote_count=100,
            popularity=50.0,
            adult=False,
            poster_path="/p101.jpg",
            backdrop_path=None,
            genre_ids=[18],
            people=[],
            keywords=[],
        )

        async def fake_fetch(content_type: str, tmdb_id: int, **kwargs):
            if tmdb_id == 101:
                return sample_item
            if tmdb_id == 102:
                raise IngestQualityGateError("Overview missing or under 20 characters")
            if tmdb_id == 103:
                raise TMDBNotFoundError("Not found")
            if tmdb_id == 104:
                raise RuntimeError("Unexpected 500 error")

        mock_pipeline.fetch_single_item = AsyncMock(side_effect=fake_fetch)
        mock_catalog_repo = MagicMock()
        mock_catalog_repo_cls.return_value = mock_catalog_repo

        result = await run_queue_ingest(limit=10, concurrency=2, batch_size=5)

        self.assertEqual(result["status"], "complete")
        self.assertEqual(result["total_processed"], 4)
        self.assertEqual(result["done"], 1)
        self.assertEqual(result["skipped"], 2)
        self.assertEqual(result["failed"], 1)

        # Assert DB actions
        mock_catalog_repo.upsert_items.assert_called_once_with([sample_item])
        mock_queue_repo.mark_done.assert_called_once_with(101, "movie")
        mock_queue_repo.mark_skipped.assert_any_call(102, "movie", reason="Overview missing or under 20 characters")
        mock_queue_repo.mark_skipped.assert_any_call(103, "tv", reason="TMDB 404 Not Found")
        mock_queue_repo.mark_failed.assert_called_once()


if __name__ == "__main__":
    unittest.main()
