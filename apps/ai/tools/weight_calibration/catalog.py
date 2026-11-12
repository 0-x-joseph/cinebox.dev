"""Read-only catalog sampling for offline calibration."""

from __future__ import annotations

import hashlib

from app.core.config import get_settings
from app.core.db import get_postgres_connection
from app.repositories.catalog import parse_embedding
from tools.weight_calibration.schema import CatalogItem


def load_catalog_sample(
    limit: int = 3000,
    seed: int = 42,
    database_url: str | None = None,
) -> list[CatalogItem]:
    """Load a deterministic sample of embedded catalog items."""
    if limit <= 0:
        raise ValueError("limit must be positive")

    settings = get_settings()
    if database_url:
        settings = settings.model_copy(update={"database_url": database_url})

    connection = get_postgres_connection(settings)
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT
                    c.tmdb_id,
                    c.content_type,
                    c.title,
                    c.text_embedding::text AS text_embedding,
                    c.release_date,
                    COALESCE(c.popularity, 0.0) AS popularity,
                    COALESCE(
                        (
                            SELECT array_agg(DISTINCT g.genre_id)
                            FROM catalog_item_genres g
                            WHERE g.catalog_tmdb_id = c.tmdb_id
                              AND g.content_type = c.content_type
                        ),
                        '{}'
                    ) AS genre_ids
                FROM catalog_items c
                WHERE c.text_embedding IS NOT NULL
                  AND c.overview IS NOT NULL
                  AND length(trim(c.overview)) >= 20
                ORDER BY md5(
                    c.tmdb_id::text || ':' || c.content_type || ':' || %s::text
                )
                LIMIT %s
                """,
                (seed, limit),
            )
            rows = cursor.fetchall()
    finally:
        connection.rollback()
        connection.close()

    return [
        CatalogItem(
            tmdb_id=row["tmdb_id"],
            content_type=row["content_type"],
            title=row["title"],
            text_embedding=parse_embedding(row["text_embedding"]).tolist(),
            release_date=row["release_date"],
            genres=list(row["genre_ids"] or []),
            popularity=float(row["popularity"] or 0.0),
        )
        for row in rows
    ]


def catalog_snapshot_hash(items: list[CatalogItem]) -> str:
    """Hash the sampled IDs and dimensions to identify a calibration snapshot."""
    digest = hashlib.sha256()
    for item in sorted(items, key=lambda row: (row.tmdb_id, row.content_type)):
        digest.update(f"{item.tmdb_id}:{item.content_type}:{len(item.text_embedding)}".encode())
        digest.update(b"\n")
    return digest.hexdigest()


def catalog_by_key(items: list[CatalogItem]) -> dict[tuple[int, str], CatalogItem]:
    """Index catalog items by the composite title key."""
    return {(item.tmdb_id, item.content_type): item for item in items}
