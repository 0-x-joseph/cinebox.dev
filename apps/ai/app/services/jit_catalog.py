from __future__ import annotations

import logging
import threading

from fastapi import BackgroundTasks

from app.core.config import Settings
from app.core.db import get_postgres_connection
from app.pipelines.ingest_catalog import CatalogIngestionPipeline, NormalizedCatalogItem
from app.repositories.catalog import CatalogRepository
from app.services.embedder import CatalogEmbedder
from app.services.poster import fetch_poster_image_sync

logger = logging.getLogger("cinebox.jit")


class JitCatalogService:
    """
    On-the-fly (JIT) catalog ingestion service.
    Orchestrates synchronous TMDB fetching, text/visual embedding generation,
    and database upserts with strict latency budgets and non-blocking background jobs.
    """

    _inflight_posters: set[tuple[int, str]] = set()
    _inflight_lock = threading.Lock()

    def __init__(
        self,
        repository: CatalogRepository,
        pipeline: CatalogIngestionPipeline,
        embedder: CatalogEmbedder,
        settings: Settings,
    ) -> None:
        self._repository = repository
        self._pipeline = pipeline
        self._embedder = embedder
        self._settings = settings

    @property
    def vision_model_ready(self) -> bool:
        """True when the CLIP model is already in memory (no cold-start bypass needed)."""
        return self._embedder.is_vision_model_loaded()

    def ensure_item(
        self,
        tmdb_id: int,
        content_type: str,
        require_people: bool = False,
    ) -> NormalizedCatalogItem | None:
        """
        Synchronously ensures that a catalog item is ingested in the database.
        If require_people is True and the item is in the DB but lacks people,
        fetches and backfills people/credits from TMDB.
        Returns the NormalizedCatalogItem on fresh ingest or backfill, or None if already complete or error.
        """
        try:
            exists = self._repository.item_exists(tmdb_id, content_type)
            if exists:
                if not require_people:
                    return None
                if self._repository.has_people(tmdb_id, content_type):
                    return None

            # Fetch fresh metadata with credits and keywords in 1 TMDB call
            item = self._pipeline.fetch_single_item_sync(
                content_type=content_type,
                tmdb_id=tmdb_id,
                language="en-US",
                apply_quality_gate=False,
            )
            if not item:
                return None

            # Build semantic representation and compute text embedding
            text_document = self._embedder.build_text_document(item)
            embeddings = self._embedder.generate_text_embeddings([text_document])
            text_embedding = embeddings[0] if embeddings else None

            # Idempotently insert full item and its child tables
            self._repository.insert_jit_full_item(
                item=item,
                text_document=text_document,
                text_embedding=text_embedding,
                embedding_version=getattr(self._embedder, "embedding_version", 1),
            )
            return item
        except Exception as e:
            logger.warning(
                f"JIT ingestion failed for {content_type}:{tmdb_id}: {e}",
                exc_info=True,
            )
            return None

    def ensure_poster_embedding(
        self,
        tmdb_id: int,
        content_type: str,
        poster_path: str | None,
        background_tasks: BackgroundTasks | None = None,
        time_budget_s: float | None = None,
    ) -> list[float] | None:
        """
        Ensures a visual poster embedding exists for an item.
        - If vision model is warm and time budget permits: synchronously downloads & embeds poster.
        - If vision model is cold: schedules background task job (if provided) and returns None immediately.
        - Never blocks request threads on cold CLIP models.
        """
        try:
            if not poster_path:
                return None

            if self._repository.has_poster_embedding(tmdb_id, content_type):
                return None

            # Cold model protection: never load CLIP in the request path
            if not self._embedder.is_vision_model_loaded():
                if background_tasks is not None:
                    self.schedule_poster_embedding_job(
                        tmdb_id=tmdb_id,
                        content_type=content_type,
                        poster_path=poster_path,
                        background_tasks=background_tasks,
                    )
                return None

            # Vision model is warm: bounded synchronous poster download
            timeout = time_budget_s or self._settings.jit_poster_download_timeout_s
            image = fetch_poster_image_sync(poster_path, timeout_s=timeout)
            if not image:
                return None

            embeddings = self._embedder.generate_poster_embeddings([image])
            if not embeddings:
                return None

            poster_emb = embeddings[0]
            self._repository.update_poster_embedding(
                tmdb_id=tmdb_id,
                content_type=content_type,
                poster_embedding=poster_emb,
                version=getattr(self._embedder, "poster_embedding_version", 1),
            )
            return poster_emb
        except Exception as e:
            logger.warning(
                f"Failed to ensure synchronous poster embedding for {content_type}:{tmdb_id}: {e}",
                exc_info=True,
            )
            return None

    def schedule_poster_embedding_job(
        self,
        tmdb_id: int,
        content_type: str,
        poster_path: str | None,
        background_tasks: BackgroundTasks,
    ) -> bool:
        """
        Schedules a background task to download and generate visual embeddings for a poster.
        Uses in-flight deduplication to avoid duplicate jobs for the same item.
        Returns True if scheduled, False if already in-flight.
        """
        if not poster_path:
            return False

        key = (tmdb_id, content_type)
        with self._inflight_lock:
            if key in self._inflight_posters:
                return False
            self._inflight_posters.add(key)

        background_tasks.add_task(
            self._background_poster_worker,
            tmdb_id=tmdb_id,
            content_type=content_type,
            poster_path=poster_path,
            settings=self._settings,
            embedder=self._embedder,
        )
        return True

    @classmethod
    def _background_poster_worker(
        cls,
        tmdb_id: int,
        content_type: str,
        poster_path: str | None,
        settings: Settings,
        embedder: CatalogEmbedder,
    ) -> None:
        """
        Background task worker running in FastAPI threadpool.
        Manages its own database connection lifecycle and deduplication cleanup.
        """
        key = (tmdb_id, content_type)
        try:
            if not poster_path:
                return

            # Check DB with dedicated connection
            conn = get_postgres_connection(settings)
            try:
                repo = CatalogRepository(conn)
                if repo.has_poster_embedding(tmdb_id, content_type):
                    return
            finally:
                conn.close()

            # Download poster (up to 15s in background)
            image = fetch_poster_image_sync(poster_path, timeout_s=15.0)
            if not image:
                return

            # Compute CLIP embeddings (will load model if cold without blocking requests)
            embeddings = embedder.generate_poster_embeddings([image])
            if not embeddings:
                return

            poster_emb = embeddings[0]
            conn = get_postgres_connection(settings)
            try:
                repo = CatalogRepository(conn)
                repo.update_poster_embedding(
                    tmdb_id=tmdb_id,
                    content_type=content_type,
                    poster_embedding=poster_emb,
                    version=getattr(embedder, "poster_embedding_version", 1),
                )
            finally:
                conn.close()
        except Exception as e:
            logger.warning(
                f"Background poster embedding failed for {content_type}:{tmdb_id}: {e}",
                exc_info=True,
            )
        finally:
            with cls._inflight_lock:
                cls._inflight_posters.discard(key)
