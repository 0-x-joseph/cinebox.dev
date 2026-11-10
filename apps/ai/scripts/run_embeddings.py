"""Generate text embeddings for catalog items."""

from __future__ import annotations

import argparse
import datetime
import logging
import time

from app.core.config import get_settings
from app.core.db import DatabaseConfigError, get_postgres_connection
from app.repositories.catalog import CatalogRepository
from app.services.embedder import CatalogEmbedder

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("cinebox.embed")


# -----------------------------------------------------------------------
# CLI
# -----------------------------------------------------------------------

def parse_args() -> argparse.Namespace:
    """Parse command-line embedding options."""
    parser = argparse.ArgumentParser(description="Generate text embeddings for catalog items.")
    parser.add_argument(
        "--batch-size",
        type=int,
        default=256,
        help="Number of items to embed and commit in one batch (default: 256).",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Maximum total number of items to process before stopping.",
    )
    return parser.parse_args()


# -----------------------------------------------------------------------
# Entry point
# -----------------------------------------------------------------------

def main() -> None:
    """Generate embeddings for catalog items at the current version."""
    args = parse_args()
    settings = get_settings()

    try:
        connection = get_postgres_connection(settings)
    except DatabaseConfigError as exc:
        logger.error(f"Database connection failed: {exc}")
        raise SystemExit(1) from exc

    try:
        repository = CatalogRepository(connection)
        embedder = CatalogEmbedder()

        # Count total items needing embeddings
        with connection.cursor() as cur:
            cur.execute(
                """
                SELECT COUNT(*) AS count
                FROM catalog_items
                WHERE embedding_version IS NULL OR embedding_version < %s
                """,
                (embedder.embedding_version,),
            )
            total_missing = cur.fetchone()["count"]

        total_target = min(total_missing, args.limit) if args.limit else total_missing
        logger.info(
            f"Starting text embedding job (version {embedder.embedding_version}): "
            f"total_missing={total_missing}, target={total_target}, batch_size={args.batch_size}."
        )

        total_processed = 0
        start_time = time.monotonic()

        while True:
            fetch_limit = args.batch_size
            if args.limit:
                fetch_limit = min(fetch_limit, args.limit - total_processed)
                if fetch_limit <= 0:
                    break

            items = repository.get_items_missing_embeddings(
                version=embedder.embedding_version,
                limit=fetch_limit,
            )

            if not items:
                logger.info("No more items need embeddings. Finished.")
                break

            documents = [embedder.build_text_document(item) for item in items]
            vectors = embedder.generate_text_embeddings(documents, normalize_embeddings=True)

            updates = [
                (
                    documents[i],
                    vectors[i],
                    embedder.embedding_version,
                    item.tmdb_id,
                    item.content_type,
                )
                for i, item in enumerate(items)
            ]
            repository.update_items_embeddings_batch(updates)

            total_processed += len(items)
            elapsed = time.monotonic() - start_time
            rate = total_processed / elapsed if elapsed > 0 else 0
            remaining = max(0, total_target - total_processed)
            eta_sec = (remaining / rate) if rate > 0 else 0
            eta_str = str(datetime.timedelta(seconds=int(eta_sec)))

            logger.info(
                f"Batch completed: +{len(items)} items | "
                f"Progress: {total_processed}/{total_target} | "
                f"Throughput: {rate:.2f} items/s | ETA: {eta_str}"
            )

            if args.limit and total_processed >= args.limit:
                logger.info(f"Reached specified limit of {args.limit}.")
                break

        total_time = time.monotonic() - start_time
        final_rate = total_processed / total_time if total_time > 0 else 0
        logger.info(
            f"Embedding job complete: {total_processed} items embedded in "
            f"{total_time:.2f}s ({final_rate:.2f} items/s)."
        )

    except Exception as exc:
        logger.error(f"Embedding failed: {exc}", exc_info=True)
        raise SystemExit(1) from exc
    finally:
        connection.close()


if __name__ == "__main__":
    main()
