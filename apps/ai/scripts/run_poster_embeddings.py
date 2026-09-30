from __future__ import annotations

import argparse
import concurrent.futures
import datetime
from io import BytesIO
import logging
import os
import signal
import sys
import time
from typing import Any

import httpx
from PIL import Image

from app.core.config import get_settings
from app.core.db import DatabaseConfigError, get_postgres_connection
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


def download_or_load_poster(
    item: dict[str, Any],
    posters_dir: str,
    image_size: str = "w342",
) -> tuple[dict[str, Any], Image.Image | None, str | None]:
    tmdb_id = item["tmdb_id"]
    content_type = item["content_type"]
    poster_path = item["poster_path"]

    save_path = poster_cache_path(posters_dir, content_type, tmdb_id)

    # 1. Try local cache
    if os.path.exists(save_path):
        try:
            image = Image.open(save_path).convert("RGB")
            return (item, image, None)
        except Exception as e:
            logger.warning(f"Cached image corrupted at {save_path}, re-downloading: {e}")

    # 2. Download from TMDB (with retry for transient network errors)
    url = f"https://image.tmdb.org/t/p/{image_size}{poster_path}"
    last_err = None
    for attempt in range(3):
        try:
            response = httpx.get(url, timeout=15.0)
            if response.status_code == 404:
                return (item, None, "TMDB 404 poster not found")
            response.raise_for_status()

            os.makedirs(os.path.dirname(save_path), exist_ok=True)
            with open(save_path, "wb") as f:
                f.write(response.content)

            image = Image.open(BytesIO(response.content)).convert("RGB")
            return (item, image, None)
        except Exception as e:
            last_err = e
            if attempt < 2:
                time.sleep(1.0)
    return (item, None, f"Download failed: {last_err}")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Generate visual embeddings for catalog posters using CLIP."
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Maximum total number of items to process before stopping.",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=50,
        help="Batch size for concurrent downloads and CLIP inference (default: 50).",
    )
    parser.add_argument(
        "--concurrency",
        type=int,
        default=10,
        help="Number of concurrent download threads (default: 10).",
    )
    parser.add_argument(
        "--image-size",
        default="w342",
        choices=["w185", "w342", "w500"],
        help="TMDB poster image resolution (default: w342).",
    )
    parser.add_argument(
        "--posters-dir",
        default=None,
        help="Directory to cache downloaded posters (default: data/posters with /tmp fallback).",
    )
    parser.add_argument(
        "--retry-failed",
        action="store_true",
        help="Ignore 24-hour backoff and retry all titles with failed poster embeddings.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    settings = get_settings()

    try:
        connection = get_postgres_connection(settings)
    except DatabaseConfigError as e:
        logger.error(f"Database connection failed: {e}")
        sys.exit(1)

    stop_requested = False

    def handle_signal(sig, frame):
        nonlocal stop_requested
        if not stop_requested:
            logger.warning("Interruption received (SIGINT). Finishing active batch...")
            stop_requested = True
        else:
            logger.warning("Second interruption. Exiting immediately.")
            sys.exit(1)

    signal.signal(signal.SIGINT, handle_signal)
    signal.signal(signal.SIGTERM, handle_signal)

    try:
        repository = CatalogRepository(connection)
        embedder = CatalogEmbedder()

        posters_dir = args.posters_dir or os.path.join(os.getcwd(), "data", "posters")
        try:
            os.makedirs(posters_dir, exist_ok=True)
        except OSError as e:
            logger.warning(f"Could not create posters dir at {posters_dir} ({e}). Falling back to /tmp/cinesphere_posters.")
            posters_dir = "/tmp/cinesphere_posters"
            os.makedirs(posters_dir, exist_ok=True)

        with connection.cursor() as cur:
            retry_sql = (
                ""
                if args.retry_failed
                else "AND (poster_embedding_attempted_at IS NULL OR poster_embedding_attempted_at < CURRENT_TIMESTAMP - INTERVAL '24 hours')"
            )
            cur.execute(
                f"""
                SELECT COUNT(*) AS count
                FROM catalog_items
                WHERE poster_path IS NOT NULL
                  AND (
                      poster_embedding IS NULL
                      OR poster_embedding_version IS NULL
                      OR poster_embedding_version < %s
                  )
                  {retry_sql}
                """,
                (embedder.poster_embedding_version,),
            )
            total_missing = cur.fetchone()["count"]

        total_target = min(total_missing, args.limit) if args.limit else total_missing
        logger.info(
            f"Starting poster embedding job (version {embedder.poster_embedding_version}): "
            f"total_missing={total_missing}, target={total_target}, batch_size={args.batch_size}, "
            f"concurrency={args.concurrency}, image_size={args.image_size}, retry_failed={args.retry_failed}."
        )

        total_processed = 0
        total_embedded = 0
        total_failed = 0
        start_time = time.monotonic()

        while not stop_requested:
            fetch_limit = args.batch_size
            if args.limit:
                fetch_limit = min(fetch_limit, args.limit - total_processed)
                if fetch_limit <= 0:
                    break

            items = repository.get_items_missing_poster_embeddings(
                version=embedder.poster_embedding_version,
                limit=fetch_limit,
                retry_failed=args.retry_failed,
            )

            if not items:
                logger.info("No more items need poster embeddings. Finished.")
                break

            # 1. Concurrently download images
            with concurrent.futures.ThreadPoolExecutor(max_workers=args.concurrency) as executor:
                futures = [
                    executor.submit(
                        download_or_load_poster,
                        item,
                        posters_dir,
                        args.image_size,
                    )
                    for item in items
                ]
                results = [f.result() for f in futures]

            successes: list[tuple[dict[str, Any], Image.Image]] = []
            failures: list[tuple[str, int, str]] = []

            for item, img, err in results:
                if img is not None:
                    successes.append((item, img))
                else:
                    failures.append((err or "Unknown error", int(item["tmdb_id"]), str(item["content_type"])))

            # 2. Batch embed successful images with CLIP
            if successes:
                images_to_embed = [img for _, img in successes]
                vectors = embedder.generate_poster_embeddings(images_to_embed, normalize_embeddings=True)
                updates = [
                    (
                        vectors[i],
                        embedder.poster_embedding_version,
                        int(item["tmdb_id"]),
                        str(item["content_type"]),
                    )
                    for i, (item, _) in enumerate(successes)
                ]
                repository.update_items_poster_embeddings_batch(updates)

            # 3. Mark failures
            if failures:
                repository.mark_poster_embeddings_failed_batch(failures)

            batch_count = len(items)
            total_processed += batch_count
            total_embedded += len(successes)
            total_failed += len(failures)

            elapsed = time.monotonic() - start_time
            rate = total_processed / elapsed if elapsed > 0 else 0
            remaining = max(0, total_target - total_processed)
            eta_sec = (remaining / rate) if rate > 0 else 0
            eta_str = str(datetime.timedelta(seconds=int(eta_sec)))

            logger.info(
                f"Batch completed: +{len(successes)} embedded, +{len(failures)} failed | "
                f"Progress: {total_processed}/{total_target} | "
                f"Throughput: {rate:.2f} items/s | ETA: {eta_str}"
            )

            if args.limit and total_processed >= args.limit:
                logger.info(f"Reached requested limit of {args.limit} items.")
                break

        total_elapsed = time.monotonic() - start_time
        final_rate = total_processed / total_elapsed if total_elapsed > 0 else 0
        logger.info(
            f"Poster embedding run complete: {total_processed} items processed "
            f"({total_embedded} embedded, {total_failed} failed) in {total_elapsed:.2f}s ({final_rate:.2f} items/s)."
        )

    finally:
        connection.close()


if __name__ == "__main__":
    main()
