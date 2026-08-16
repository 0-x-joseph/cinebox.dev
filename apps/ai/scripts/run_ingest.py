from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys

from app.core.config import get_settings
from app.core.db import DatabaseConfigError, get_postgres_connection
from app.core.tmdb import TMDBClient, TMDBClientError
from app.pipelines.ingest_catalog import (
    CATALOG_SOURCE_NAMES,
    CONTENT_TYPES,
    CatalogIngestionPipeline,
)
from app.repositories.catalog import CatalogRepository


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run catalog ingestion against TMDB.")
    parser.add_argument(
        "--content-type",
        choices=CONTENT_TYPES,
        action="append",
        help="Catalog type to ingest. Repeat to include both movie and tv. Defaults to all.",
    )
    parser.add_argument(
        "--source",
        choices=CATALOG_SOURCE_NAMES,
        action="append",
        help="Catalog source to ingest. Repeat for multiple sources. Defaults to all.",
    )
    parser.add_argument(
        "--page",
        type=int,
        default=1,
        help="First TMDB page number to fetch.",
    )
    parser.add_argument(
        "--pages",
        type=int,
        default=1,
        help="Number of pages to fetch per source.",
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


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("cinesphere.ingest")

async def run_ingest(
    *,
    content_types: list[str] | None,
    sources: list[str] | None,
    page: int,
    pages: int,
    language: str,
    limit: int,
    persist: bool,
) -> dict[str, object]:
    settings = get_settings()
    tmdb_client = TMDBClient(settings)
    pipeline = CatalogIngestionPipeline(tmdb_client)
    items = []
    seen: set[tuple[int, str]] = set()
    persisted_count = 0
    connection = get_postgres_connection(settings) if persist else None

    try:
        repository = CatalogRepository(connection) if connection else None
        if repository:
            repository.init_schema()

        async for batch in pipeline.iter_source_pages(
            source_names=sources,
            content_types=content_types,
            start_page=page,
            pages=pages,
            language=language,
        ):
            new_items = []
            for item in batch.items:
                key = (item.tmdb_id, item.content_type)
                if key in seen:
                    continue
                seen.add(key)
                items.append(item)
                new_items.append(item)

            if repository and new_items:
                inserted = repository.upsert_items(new_items)
                persisted_count += inserted
                logger.info(f"Upserted {inserted} items into database.")
    finally:
        if connection:
            connection.close()

    return {
        "count": len(items),
        "persisted": persisted_count,
        "sources": sources or list(CATALOG_SOURCE_NAMES),
        "content_types": content_types or list(CONTENT_TYPES),
        "start_page": page,
        "pages": pages,
        "items": [item.to_dict() for item in items[:limit]],
    }


def main() -> None:
    args = parse_args()
    try:
        rows = asyncio.run(
            run_ingest(
                content_types=args.content_type,
                sources=args.source,
                page=args.page,
                pages=args.pages,
                language=args.language,
                limit=args.limit,
                persist=args.persist,
            )
        )
    except (DatabaseConfigError, TMDBClientError, ValueError) as exc:
        logger.error(f"ingest failed: {exc}")
        raise SystemExit(1) from exc

    logger.info(f"Ingestion complete: {rows['count']} items processed, {rows['persisted']} persisted.")
    # We still print the JSON result to stdout in case a process is piping the output
    print(json.dumps(rows, indent=2))


if __name__ == "__main__":
    main()
