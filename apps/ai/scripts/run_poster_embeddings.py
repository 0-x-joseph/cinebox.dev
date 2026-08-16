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

    repository = CatalogRepository(connection)
    
    logger.info("Initializing CLIP vision model...")
    embedder = CatalogEmbedder()
    
    total_processed = 0
    batch_size = 50
    posters_dir = os.path.join(os.getcwd(), "data", "posters")

    while True:
        items = repository.get_items_missing_poster_embeddings(limit=batch_size)
        if not items:
            logger.info("No more items need poster embeddings. Finished.")
            break

        logger.info(f"Fetched {len(items)} items. Downloading and embedding posters...")
        
        for item in items:
            tmdb_id = item["tmdb_id"]
            content_type = item["content_type"]
            poster_path = item["poster_path"]
            
            # TMDB image base URL
            image_url = f"https://image.tmdb.org/t/p/w500{poster_path}"
            save_path = os.path.join(posters_dir, f"{tmdb_id}.jpg")
            
            image = None
            if os.path.exists(save_path):
                # Load from disk if we already downloaded it
                try:
                    image = Image.open(save_path).convert("RGB")
                except Exception as e:
                    logger.error(f"Failed to load cached image {save_path}: {e}")
            
            if not image:
                image = download_image(image_url, save_path)
                
            if image:
                embedding = embedder.generate_poster_embeddings([image])[0]
                repository.update_item_poster_embedding(tmdb_id, content_type, embedding)
            else:
                # If it failed to download, we can't embed it, so just mock a zero vector or skip
                # Actually, leaving it NULL will cause infinite loop. Let's write a zero-vector so it's marked as processed.
                # A better approach is another column, but for now we'll write an empty vector (512 dims)
                zero_vector = [0.0] * 512
                repository.update_item_poster_embedding(tmdb_id, content_type, zero_vector)

            total_processed += 1
            if limit and total_processed >= limit:
                logger.info(f"Reached requested limit of {limit} items.")
                return

        logger.info(f"Processed {total_processed} items...")


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate visual embeddings for catalog posters using CLIP.")
    parser.add_argument("--limit", type=int, help="Maximum number of items to process in this run.")
    args = parser.parse_args()

    run_embedder(limit=args.limit)


if __name__ == "__main__":
    main()
