import argparse
import logging
import os
import sys
import httpx
from PIL import Image
from io import BytesIO

from app.core.config import get_settings
from app.core.db import get_postgres_connection, DatabaseConfigError
from app.repositories.catalog import CatalogRepository
from app.services.embedder import CatalogEmbedder

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("cinesphere.poster-embed")


def poster_cache_path(posters_dir: str, content_type: str, tmdb_id: int) -> str:
    """Return a collision-safe cache path across TMDB movie and TV namespaces."""
    return os.path.join(posters_dir, f"{content_type}_{tmdb_id}.jpg")


def download_image(url: str, save_path: str) -> Image.Image | None:
    try:
        response = httpx.get(url, timeout=10.0)
        response.raise_for_status()
        
        # Ensure directory exists
        os.makedirs(os.path.dirname(save_path), exist_ok=True)
        
        # Save image
        with open(save_path, "wb") as f:
            f.write(response.content)
            
        return Image.open(BytesIO(response.content)).convert("RGB")
    except Exception as e:
        logger.error(f"Failed to download image from {url}: {e}")
        return None


def run_embedder(limit: int) -> None:
    settings = get_settings()
    try:
        connection = get_postgres_connection(settings)
    except DatabaseConfigError as e:
        logger.error(str(e))
        sys.exit(1)

    try:
        repository = CatalogRepository(connection)

        logger.info("Initializing CLIP vision model...")
        embedder = CatalogEmbedder()

        total_processed = 0
        batch_size = 50
        posters_dir = os.path.join(os.getcwd(), "data", "posters")

        while True:
            items = repository.get_items_missing_poster_embeddings(
                version=embedder.poster_embedding_version,
                limit=batch_size,
            )
            if not items:
                logger.info("No more items need poster embeddings. Finished.")
                break

            logger.info(f"Fetched {len(items)} items. Downloading and embedding posters...")

            for item in items:
                tmdb_id = item["tmdb_id"]
                content_type = item["content_type"]
                poster_path = item["poster_path"]

                image_url = f"https://image.tmdb.org/t/p/w500{poster_path}"
                save_path = poster_cache_path(posters_dir, content_type, tmdb_id)

                image = None
                if os.path.exists(save_path):
                    try:
                        image = Image.open(save_path).convert("RGB")
                    except Exception as e:
                        logger.error(f"Failed to load cached image {save_path}: {e}")

                if not image:
                    image = download_image(image_url, save_path)

                if image:
                    embedding = embedder.generate_poster_embeddings([image])[0]
                    repository.update_item_poster_embedding(
                        tmdb_id,
                        content_type,
                        embedding,
                        version=embedder.poster_embedding_version,
                    )
                else:
                    repository.mark_poster_embedding_failed(
                        tmdb_id,
                        content_type,
                        "Poster download or decode failed",
                    )

                total_processed += 1
                if limit and total_processed >= limit:
                    logger.info(f"Reached requested limit of {limit} items.")
                    return

            logger.info(f"Processed {total_processed} items...")
    finally:
        connection.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate visual embeddings for catalog posters using CLIP.")
    parser.add_argument("--limit", type=int, help="Maximum number of items to process in this run.")
    args = parser.parse_args()

    run_embedder(limit=args.limit)


if __name__ == "__main__":
    main()
