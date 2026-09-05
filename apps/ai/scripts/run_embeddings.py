import argparse
import logging
import sys

from app.core.config import get_settings
from app.core.db import DatabaseConfigError, get_postgres_connection
from app.repositories.catalog import CatalogRepository
from app.services.embedder import CatalogEmbedder

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("cinesphere.embed")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Generate text embeddings for catalog items.")
    parser.add_argument(
        "--batch-size",
        type=int,
        default=50,
        help="Number of items to embed in one batch.",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Maximum total number of items to process before stopping.",
    )
    return parser.parse_args()


def main() -> None:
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
        
        total_processed = 0
        logger.info(f"Starting embedding job (version {embedder.embedding_version})...")
        
        while True:
            fetch_limit = args.batch_size
            if args.limit:
                fetch_limit = min(fetch_limit, args.limit - total_processed)
                if fetch_limit <= 0:
                    break
                    
            items = repository.get_items_missing_embeddings(
                version=embedder.embedding_version,
                limit=fetch_limit
            )
            
            if not items:
                logger.info("No more items need embeddings. Finished.")
                break
                
            logger.info(f"Fetched {len(items)} items. Building documents...")
            documents = [embedder.build_text_document(item) for item in items]
            
            logger.info("Generating embeddings (this may take a moment)...")
            vectors = embedder.generate_text_embeddings(documents)
            
            logger.info("Updating database...")
            for i, item in enumerate(items):
                repository.update_item_embeddings(
                    tmdb_id=item.tmdb_id,
                    content_type=item.content_type,
                    text_document=documents[i],
                    text_embedding=vectors[i],
                    version=embedder.embedding_version,
                )
                
            total_processed += len(items)
            logger.info(f"Processed {total_processed} total items.")
            
            if args.limit and total_processed >= args.limit:
                logger.info(f"Reached specified limit of {args.limit}.")
                break
                
    except Exception as exc:
        logger.error(f"Embedding failed: {exc}", exc_info=True)
        raise SystemExit(1) from exc
    finally:
        connection.close()


if __name__ == "__main__":
    main()
