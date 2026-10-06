from __future__ import annotations

import logging
from typing import Any

from app.core.config import Settings
from app.pipelines.ingest_catalog import CatalogIngestionPipeline, NormalizedCatalogItem
from app.repositories.catalog import CatalogRepository
from app.services.embedder import CatalogEmbedder

logger = logging.getLogger("cinebox.jit")


class JitCatalogService:
    """
    On-the-fly (JIT) catalog ingestion service.
    Orchestrates synchronous TMDB fetching, embedding generation,
    and database upserts for missing or partially-ingested catalog items.
    """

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
