from __future__ import annotations

import time
import unittest
from unittest.mock import MagicMock, patch

from fastapi import BackgroundTasks

from app.core.config import Settings
from app.pipelines.ingest_catalog import NormalizedCatalogItem, NormalizedPerson
from app.services.jit_catalog import JitCatalogService


class JitCatalogServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.mock_repo = MagicMock()
        self.mock_pipeline = MagicMock()
        self.mock_embedder = MagicMock()
        self.mock_settings = MagicMock(spec=Settings)
        self.mock_settings.jit_poster_download_timeout_s = 0.8

        self.service = JitCatalogService(
            repository=self.mock_repo,
            pipeline=self.mock_pipeline,
            embedder=self.mock_embedder,
            settings=self.mock_settings,
        )

    def test_ensure_item_already_exists_no_require_people(self) -> None:
        self.mock_repo.item_exists.return_value = True

        result = self.service.ensure_item(550, "movie", require_people=False)

        self.assertIsNone(result)
        self.mock_pipeline.fetch_single_item_sync.assert_not_called()

    def test_ensure_item_exists_with_people(self) -> None:
        self.mock_repo.item_exists.return_value = True
        self.mock_repo.has_people.return_value = True

        result = self.service.ensure_item(550, "movie", require_people=True)

        self.assertIsNone(result)
        self.mock_pipeline.fetch_single_item_sync.assert_not_called()

    def test_ensure_item_half_ingested_backfills_people(self) -> None:
        self.mock_repo.item_exists.return_value = True
        self.mock_repo.has_people.return_value = False

        fake_item = NormalizedCatalogItem(
            tmdb_id=550,
            content_type="movie",
            title="Fight Club",
            original_title="Fight Club",
            overview="An insomniac...",
            original_language="en",
            release_date="1999-10-15",
            vote_average=8.4,
            vote_count=28000,
            popularity=60.0,
            adult=False,
            poster_path="/fc.jpg",
            backdrop_path=None,
            genre_ids=[18],
            people=[NormalizedPerson(7467, "David Fincher", "crew")],
            keywords=[],
        )
        self.mock_pipeline.fetch_single_item_sync.return_value = fake_item
        self.mock_embedder.build_text_document.return_value = "Doc"
        self.mock_embedder.generate_text_embeddings.return_value = [[0.1] * 384]

        result = self.service.ensure_item(550, "movie", require_people=True)

        self.assertEqual(result, fake_item)
        self.mock_pipeline.fetch_single_item_sync.assert_called_once_with(
            content_type="movie",
            tmdb_id=550,
            language="en-US",
            apply_quality_gate=False,
        )
        self.mock_repo.insert_jit_full_item.assert_called_once()

    def test_ensure_item_fresh_fetches_and_persists(self) -> None:
        self.mock_repo.item_exists.return_value = False

        fake_item = NormalizedCatalogItem(
            tmdb_id=101,
            content_type="tv",
            title="Fresh Series",
            original_title="Fresh Series",
            overview="Overview...",
            original_language="en",
            release_date=None,
            vote_average=8.0,
            vote_count=100,
            popularity=20.0,
            adult=False,
            poster_path="/fresh.jpg",
            backdrop_path=None,
            genre_ids=[],
            people=[],
            keywords=[],
        )
        self.mock_pipeline.fetch_single_item_sync.return_value = fake_item
        self.mock_embedder.build_text_document.return_value = "Fresh Doc"
        self.mock_embedder.generate_text_embeddings.return_value = [[0.2] * 384]

        result = self.service.ensure_item(101, "tv")

        self.assertEqual(result, fake_item)
        self.mock_repo.insert_jit_full_item.assert_called_once()

    def test_ensure_item_error_boundary_returns_none(self) -> None:
        self.mock_repo.item_exists.return_value = False
        self.mock_pipeline.fetch_single_item_sync.side_effect = RuntimeError("TMDB unreachable")

        # Must NOT raise exception to callers
        result = self.service.ensure_item(999, "movie")
        self.assertIsNone(result)

    def test_ensure_poster_embedding_cold_model_defers_to_background_tasks(self) -> None:
        self.mock_repo.has_poster_embedding.return_value = False
        self.mock_embedder.is_vision_model_loaded.return_value = False

        bg_tasks = MagicMock(spec=BackgroundTasks)
        result = self.service.ensure_poster_embedding(
            tmdb_id=550,
            content_type="movie",
            poster_path="/fc.jpg",
            background_tasks=bg_tasks,
        )

        self.assertIsNone(result)
        # Never call generate_poster_embeddings in request path
        self.mock_embedder.generate_poster_embeddings.assert_not_called()
        bg_tasks.add_task.assert_called_once()

    @patch("app.services.jit_catalog.fetch_poster_image_sync")
    def test_ensure_poster_embedding_warm_model_synchronous_success(
        self, mock_fetch_image
    ) -> None:
        self.mock_repo.has_poster_embedding.return_value = False
        self.mock_embedder.is_vision_model_loaded.return_value = True

        mock_image = object()
        mock_fetch_image.return_value = mock_image
        self.mock_embedder.generate_poster_embeddings.return_value = [[0.3] * 512]

        result = self.service.ensure_poster_embedding(
            tmdb_id=550,
            content_type="movie",
            poster_path="/fc.jpg",
            time_budget_s=1.0,
        )

        self.assertEqual(result, [0.3] * 512)
        mock_fetch_image.assert_called_once_with("/fc.jpg", timeout_s=1.0)
        self.mock_repo.update_poster_embedding.assert_called_once()

    def test_schedule_poster_embedding_in_flight_deduplication(self) -> None:
        bg_tasks = MagicMock(spec=BackgroundTasks)

        # Clear set for isolation
        JitCatalogService._inflight_posters.clear()

        first = self.service.schedule_poster_embedding_job(
            550, "movie", "/fc.jpg", bg_tasks
        )
        second = self.service.schedule_poster_embedding_job(
            550, "movie", "/fc.jpg", bg_tasks
        )

        self.assertTrue(first)
        self.assertFalse(second)
        self.assertEqual(bg_tasks.add_task.call_count, 1)

        # Cleanup
        JitCatalogService._inflight_posters.clear()


    def test_ensure_item_logs_ingestion_lifecycle(self) -> None:
        fake_item = NormalizedCatalogItem(
            tmdb_id=550,
            content_type="movie",
            title="Fight Club",
            original_title="Fight Club",
            overview="An insomniac...",
            original_language="en",
            release_date="1999-10-15",
            vote_average=8.4,
            vote_count=28000,
            popularity=60.0,
            adult=False,
            poster_path="/fc.jpg",
            backdrop_path=None,
            genre_ids=[18],
            people=[],
            keywords=[],
        )
        self.mock_repo.item_exists.return_value = False
        self.mock_pipeline.fetch_single_item_sync.return_value = fake_item
        self.mock_embedder.build_text_document.return_value = "Doc"
        self.mock_embedder.generate_text_embeddings.return_value = [[0.1] * 384]

        with self.assertLogs("cinebox.jit", level="INFO") as captured:
            self.service.ensure_item(550, "movie")

        record = next(r for r in captured.records if r.getMessage() == "JIT item ingested")
        extra = record.__dict__
        self.assertEqual(extra["jit.item"], "movie:550")
        self.assertFalse(extra["jit.item_exists"])
        self.assertFalse(extra["jit.backfilled_people"])
        self.assertIn("jit.tmdb_fetch_ms", extra)
        self.assertIn("jit.embed_ms", extra)

    def test_ensure_poster_embedding_logs_cold_model_deferral(self) -> None:
        JitCatalogService._inflight_posters.clear()
        self.mock_repo.has_poster_embedding.return_value = False
        self.mock_embedder.is_vision_model_loaded.return_value = False
        background_tasks = BackgroundTasks()

        with self.assertLogs("cinebox.jit", level="INFO") as captured:
            result = self.service.ensure_poster_embedding(
                tmdb_id=550,
                content_type="movie",
                poster_path="/fc.jpg",
                background_tasks=background_tasks,
            )

        self.assertIsNone(result)
        record = next(
            r for r in captured.records if r.getMessage() == "JIT poster embedding deferred to background"
        )
        extra = record.__dict__
        self.assertEqual(extra["jit.item"], "movie:550")
        self.assertFalse(extra["jit.clip_loaded"])
        self.assertTrue(extra["jit.deferred_to_background"])
        self.assertTrue(extra["jit.background_scheduled"])
        self.assertEqual(len(background_tasks.tasks), 1)

    def test_stale_inflight_job_is_reclaimed(self) -> None:
        """A worker that dies must not block retries forever."""
        self.mock_settings.jit_inflight_ttl_s = 300.0
        JitCatalogService._inflight_posters.clear()
        key = (550, "movie")
        JitCatalogService._inflight_posters[key] = (
            "stale-token",
            time.monotonic() - 10_000,
        )

        background_tasks = BackgroundTasks()
        scheduled = self.service.schedule_poster_embedding_job(
            tmdb_id=550,
            content_type="movie",
            poster_path="/fc.jpg",
            background_tasks=background_tasks,
        )

        self.assertTrue(scheduled, "a job older than the TTL must be reschedulable")
        self.assertEqual(len(background_tasks.tasks), 1)
        JitCatalogService._inflight_posters.clear()

    def test_fresh_inflight_job_is_still_deduplicated(self) -> None:
        self.mock_settings.jit_inflight_ttl_s = 300.0
        JitCatalogService._inflight_posters.clear()
        background_tasks = BackgroundTasks()

        first = self.service.schedule_poster_embedding_job(
            tmdb_id=551, content_type="movie", poster_path="/x.jpg", background_tasks=background_tasks
        )
        second = self.service.schedule_poster_embedding_job(
            tmdb_id=551, content_type="movie", poster_path="/x.jpg", background_tasks=background_tasks
        )

        self.assertTrue(first)
        self.assertFalse(second, "a fresh job must still deduplicate")
        self.assertEqual(len(background_tasks.tasks), 1)
        JitCatalogService._inflight_posters.clear()

    def test_finishing_stale_job_does_not_remove_newer_marker(self) -> None:
        key = (552, "movie")
        JitCatalogService._inflight_posters.clear()
        JitCatalogService._inflight_posters[key] = ("new-token", time.monotonic())

        JitCatalogService._release_inflight(key, "old-token")
        self.assertIn(key, JitCatalogService._inflight_posters)

        JitCatalogService._release_inflight(key, "new-token")
        self.assertNotIn(key, JitCatalogService._inflight_posters)

    def test_vision_model_load_is_bounded(self) -> None:
        """A stalled model load must return instead of hanging the worker."""

        class HangingEmbedder:
            def load_vision_model(self) -> None:
                time.sleep(30)

        started = time.monotonic()
        loaded = JitCatalogService._load_vision_model_with_timeout(HangingEmbedder(), 0.2)

        self.assertFalse(loaded)
        self.assertLess(time.monotonic() - started, 5.0)

if __name__ == "__main__":
    unittest.main()
