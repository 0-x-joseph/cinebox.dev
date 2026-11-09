"""Just-in-time catalog ingestion and deferred poster embeddings."""

from __future__ import annotations

import logging
import threading
import time
import uuid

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

    # key -> (job token, monotonic start time); the token lets a finishing job
    # remove only its own entry, not a newer job that reclaimed the key.
    _inflight_posters: dict[tuple[int, str], tuple[str, float]] = {}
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

    # -----------------------------------------------------------------------
    # Item resolution
    # -----------------------------------------------------------------------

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
            backfilling_people = False
            if exists:
                if not require_people:
                    return None
                if self._repository.has_people(tmdb_id, content_type):
                    return None
                backfilling_people = True

            # Fetch fresh metadata with credits and keywords in 1 TMDB call
            fetch_start = time.perf_counter()
            item = self._pipeline.fetch_single_item_sync(
                content_type=content_type,
                tmdb_id=tmdb_id,
                language="en-US",
                apply_quality_gate=False,
            )
            fetch_ms = round((time.perf_counter() - fetch_start) * 1000, 2)
            if not item:
                logger.info(
                    "JIT item fetch returned nothing",
                    extra={
                        "jit.item": f"{content_type}:{tmdb_id}",
                        "jit.item_exists": exists,
                        "jit.tmdb_fetch_ms": fetch_ms,
                    },
                )
                return None

            # Build semantic representation and compute text embedding
            embed_start = time.perf_counter()
            text_document = self._embedder.build_text_document(item)
            embeddings = self._embedder.generate_text_embeddings([text_document])
            text_embedding = embeddings[0] if embeddings else None
            embed_ms = round((time.perf_counter() - embed_start) * 1000, 2)

            # Idempotently insert full item and its child tables
            self._repository.insert_jit_full_item(
                item=item,
                text_document=text_document,
                text_embedding=text_embedding,
                embedding_version=getattr(self._embedder, "embedding_version", 1),
            )
            logger.info(
                "JIT item ingested",
                extra={
                    "jit.item": f"{content_type}:{tmdb_id}",
                    "jit.item_exists": exists,
                    "jit.backfilled_people": backfilling_people,
                    "jit.tmdb_fetch_ms": fetch_ms,
                    "jit.embed_ms": embed_ms,
                },
            )
            return item
        except Exception as e:
            logger.warning(
                f"JIT ingestion failed for {content_type}:{tmdb_id}: {e}",
                exc_info=True,
                extra={"jit.item": f"{content_type}:{tmdb_id}"},
            )
            return None

    # -----------------------------------------------------------------------
    # Poster embedding
    # -----------------------------------------------------------------------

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

            item_key = f"{content_type}:{tmdb_id}"

            # Cold model protection: never load CLIP in the request path
            if not self._embedder.is_vision_model_loaded():
                scheduled = False
                if background_tasks is not None:
                    scheduled = self.schedule_poster_embedding_job(
                        tmdb_id=tmdb_id,
                        content_type=content_type,
                        poster_path=poster_path,
                        background_tasks=background_tasks,
                    )
                logger.info(
                    "JIT poster embedding deferred to background",
                    extra={
                        "jit.item": item_key,
                        "jit.clip_loaded": False,
                        "jit.deferred_to_background": True,
                        "jit.background_scheduled": scheduled,
                    },
                )
                return None

            # Vision model is warm: bounded synchronous poster download
            timeout = time_budget_s or self._settings.jit_poster_download_timeout_s
            download_start = time.perf_counter()
            image = fetch_poster_image_sync(poster_path, timeout_s=timeout)
            download_ms = round((time.perf_counter() - download_start) * 1000, 2)
            if not image:
                logger.info(
                    "JIT poster download failed or timed out",
                    extra={
                        "jit.item": item_key,
                        "jit.clip_loaded": True,
                        "jit.poster_download_ms": download_ms,
                        "jit.timeout_s": timeout,
                    },
                )
                return None

            embed_start = time.perf_counter()
            embeddings = self._embedder.generate_poster_embeddings([image])
            embed_ms = round((time.perf_counter() - embed_start) * 1000, 2)
            if not embeddings:
                return None

            poster_emb = embeddings[0]
            self._repository.update_poster_embedding(
                tmdb_id=tmdb_id,
                content_type=content_type,
                poster_embedding=poster_emb,
                version=getattr(self._embedder, "poster_embedding_version", 1),
            )
            logger.info(
                "JIT poster embedding stored",
                extra={
                    "jit.item": item_key,
                    "jit.clip_loaded": True,
                    "jit.poster_download_ms": download_ms,
                    "jit.embed_ms": embed_ms,
                },
            )
            return poster_emb
        except Exception as e:
            logger.warning(
                f"Failed to ensure synchronous poster embedding for {content_type}:{tmdb_id}: {e}",
                exc_info=True,
                extra={"jit.item": f"{content_type}:{tmdb_id}"},
            )
            return None

    # -----------------------------------------------------------------------
    # Background jobs
    # -----------------------------------------------------------------------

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
        now = time.monotonic()
        ttl_s = getattr(self._settings, "jit_inflight_ttl_s", 300.0)
        token = uuid.uuid4().hex
        with self._inflight_lock:
            entry = self._inflight_posters.get(key)
            started = entry[1] if entry is not None else None
            if started is not None and (now - started) < ttl_s:
                logger.info(
                    "JIT poster job already in flight",
                    extra={
                        "jit.item": f"{content_type}:{tmdb_id}",
                        "jit.inflight_dedup_hit": True,
                        "jit.inflight_age_s": round(now - started, 1),
                    },
                )
                return False
            if started is not None:
                logger.warning(
                    "Reclaimed a stale JIT poster job",
                    extra={
                        "jit.item": f"{content_type}:{tmdb_id}",
                        "jit.inflight_age_s": round(now - started, 1),
                        "jit.inflight_ttl_s": ttl_s,
                    },
                )
            self._inflight_posters[key] = (token, now)

        background_tasks.add_task(
            self._background_poster_worker,
            tmdb_id=tmdb_id,
            content_type=content_type,
            poster_path=poster_path,
            settings=self._settings,
            embedder=self._embedder,
            token=token,
        )
        return True

    @classmethod
    def _release_inflight(cls, key: tuple[int, str], token: str) -> None:
        """Remove the marker only if this job still owns it."""
        with cls._inflight_lock:
            entry = cls._inflight_posters.get(key)
            if entry is not None and entry[0] == token:
                cls._inflight_posters.pop(key, None)

    # -----------------------------------------------------------------------
    # Model loading
    # -----------------------------------------------------------------------

    @staticmethod
    def _load_vision_model_with_timeout(embedder: CatalogEmbedder, timeout_s: float) -> bool:
        """
        Load the vision model in a daemon thread, bounded by ``timeout_s``.

        The underlying model load has no timeout of its own and can stall on a slow or
        unreachable model host. Bounding it here keeps a stalled load from occupying the
        worker (and its in-flight key) indefinitely; the thread is left to finish on its
        own and the next request can retry.
        """
        done = threading.Event()

        def _load() -> None:
            """Load the vision model and signal completion."""
            try:
                embedder.load_vision_model()
            except Exception:
                pass
            finally:
                done.set()

        threading.Thread(target=_load, name="clip-model-load", daemon=True).start()
        return done.wait(timeout=timeout_s)

    @classmethod
    def _background_poster_worker(
        cls,
        tmdb_id: int,
        content_type: str,
        poster_path: str | None,
        settings: Settings,
        embedder: CatalogEmbedder,
        token: str,
    ) -> None:
        """
        Background task worker running in FastAPI threadpool.
        Manages its own database connection lifecycle and deduplication cleanup.
        """
        key = (tmdb_id, content_type)
        item_key = f"{content_type}:{tmdb_id}"
        started = time.perf_counter()
        stored = False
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

            # Load the vision model with a bound before using it: an unbounded load can
            # stall on the model host and would hold this job (and its in-flight key).
            if not embedder.is_vision_model_loaded():
                load_timeout_s = getattr(settings, "jit_model_load_timeout_s", 120.0)
                if not cls._load_vision_model_with_timeout(embedder, load_timeout_s):
                    logger.warning(
                        "Vision model load timed out; seed left unembedded for a later retry",
                        extra={
                            "jit.item": item_key,
                            "jit.model_load_timeout_s": load_timeout_s,
                        },
                    )
                    return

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
                stored = True
            finally:
                conn.close()
        except Exception as e:
            logger.warning(
                f"Background poster embedding failed for {content_type}:{tmdb_id}: {e}",
                exc_info=True,
                extra={"jit.item": item_key},
            )
        finally:
            logger.info(
                "JIT background poster embedding finished",
                extra={
                    "jit.item": item_key,
                    "jit.stored": stored,
                    "jit.background_completed_ms": round((time.perf_counter() - started) * 1000, 2),
                },
            )
            cls._release_inflight(key, token)
