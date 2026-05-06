from __future__ import annotations

import argparse
import asyncio
import json
import sys
from collections.abc import Sequence

from app.core.config import get_settings
from app.core.db import DatabaseConfigError, get_sqlite_connection
from app.core.tmdb import TMDBClient, TMDBClientError
from app.pipelines.ingest_catalog import CatalogIngestionPipeline, CONTENT_TYPES
from app.repositories.catalog import CatalogRepository


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run catalog ingestion against TMDB.")
    parser.add_argument(
        "--content-type",
        choices=CONTENT_TYPES,
        default="movie",
        help="Catalog type to ingest.",
    )
    parser.add_argument(
        "--page",
        type=int,
        default=1,
        help="TMDB page number to fetch.",
    )
    parser.add_argument(
        "--language",
        default="en-US",
        help="TMDB language code.",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=5,
        help="Maximum number of normalized items to print.",
    )
    parser.add_argument(
        "--persist",
        action="store_true",
        help="Persist normalized items into the configured catalog database.",
    )
    return parser.parse_args()


async def run_ingest(
    *,
    content_type: str,
    page: int,
    language: str,
    limit: int,
    persist: bool,
) -> dict[str, object]:
    settings = get_settings()
    tmdb_client = TMDBClient(settings)
    pipeline = CatalogIngestionPipeline(tmdb_client)
    items = await pipeline.ingest_popular(
        content_type=content_type,
        page=page,
        language=language,
    )

    persisted_count = 0
    if persist:
        connection = get_sqlite_connection(settings)
        try:
            repository = CatalogRepository(connection)
            repository.init_schema()
            persisted_count = repository.upsert_items(items)
        finally:
            connection.close()

    return {
        "count": len(items),
        "persisted": persisted_count,
        "items": [item.to_dict() for item in items[:limit]],
    }


def main() -> None:
    args = parse_args()
    try:
        rows = asyncio.run(
            run_ingest(
                content_type=args.content_type,
                page=args.page,
                language=args.language,
                limit=args.limit,
                persist=args.persist,
            )
        )
    except (DatabaseConfigError, TMDBClientError, ValueError) as exc:
        print(f"ingest failed: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc

    print(json.dumps(rows, indent=2))


if __name__ == "__main__":
    main()
