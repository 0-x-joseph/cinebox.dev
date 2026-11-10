"""Catalog ingestion CLI."""

from __future__ import annotations

import argparse
import asyncio
import datetime
import json
import logging
import signal
import sys
import time
from typing import Any

from app.core.config import get_settings
from app.core.db import DatabaseConfigError, get_postgres_connection
from app.core.tmdb import (
    TMDBClient,
    TMDBClientError,
    TMDBNotFoundError,
    TMDBRateLimitError,
)
from app.pipelines.ingest_catalog import (
    CATALOG_SOURCE_NAMES,
    CONTENT_TYPES,
    CatalogIngestionPipeline,
    IngestQualityGateError,
    NormalizedCatalogItem,
)
from app.repositories.catalog import CatalogRepository
from app.repositories.ingest_queue import IngestQueueRepository

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("cinebox.ingest")


# -----------------------------------------------------------------------
# CLI
# -----------------------------------------------------------------------

def parse_args() -> argparse.Namespace:
    """Parse command-line ingestion options."""
    parser = argparse.ArgumentParser(description="Run catalog ingestion against TMDB.")
    parser.add_argument(
        "--queue",
        action="store_true",
        help="Run ingestion in queue mode from the ingest_queue table.",
    )
    parser.add_argument(
        "--concurrency",
        type=int,
        default=12,
        help="Max concurrent TMDB API requests in queue mode (default: 12).",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=500,
        help="Batch size claimed and committed in queue mode (default: 500).",
    )
    parser.add_argument(
        "--cast-limit",
        type=int,
        default=15,
        help="Maximum number of cast members normalized per item (default: 15).",
    )
    parser.add_argument(
        "--stale-minutes",
        type=int,
        default=30,
        help="Reset in_progress items older than this duration at startup (default: 30).",
    )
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
        default=None,
        help="Maximum items to ingest in queue mode, or maximum items to print in crawl mode.",
    )
    parser.add_argument(
        "--persist",
        action="store_true",
        help="Persist normalized items into the configured catalog database.",
    )
    return parser.parse_args()


# -----------------------------------------------------------------------
# Queue ingestion
# -----------------------------------------------------------------------

async def run_queue_ingest(
    *,
    limit: int | None = None,
    concurrency: int = 12,
    batch_size: int = 500,
    cast_limit: int = 15,
    language: str = "en-US",
    stale_minutes: int = 30,
) -> dict[str, Any]:
    """Drain the ingestion queue with bounded concurrency until empty or stopped."""
    settings = get_settings()
    connection = get_postgres_connection(settings)
    tmdb_client = TMDBClient(settings)
    pipeline = CatalogIngestionPipeline(tmdb_client)

    queue_repo = IngestQueueRepository(connection)
    catalog_repo = CatalogRepository(connection)

    # 1. Reset stale in-progress rows
    stale_reset = queue_repo.reset_stale_in_progress(stale_minutes=stale_minutes)
    if stale_reset > 0:
        logger.info(f"Reset {stale_reset} stale in_progress rows to pending.")

    initial_counts = queue_repo.get_status_counts()
    logger.info(
        f"Starting queue ingest: limit={limit}, concurrency={concurrency}, batch_size={batch_size}. "
        f"Initial queue status: {initial_counts}"
    )

    stop_requested = False

    def handle_signal():
        """Request a graceful stop, or exit on a second signal."""
        nonlocal stop_requested
        if not stop_requested:
            logger.warning("Interruption received (SIGINT/SIGTERM). Stopping gracefully after in-flight tasks...")
            stop_requested = True
        else:
            logger.warning("Second interruption received. Forcing exit.")
            sys.exit(1)

    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, handle_signal)
        except (NotImplementedError, RuntimeError):
            pass

    total_processed = 0
    total_done = 0
    total_skipped = 0
    total_failed = 0
    start_time = time.monotonic()

    in_flight_keys: set[tuple[int, str]] = set()

    try:
        semaphore = asyncio.Semaphore(concurrency)

        while not stop_requested:
            remaining = (limit - total_processed) if limit is not None else batch_size
            if remaining <= 0:
                break

            claim_limit = min(batch_size, remaining)
            batch = queue_repo.claim_next_batch(limit=claim_limit)
            if not batch:
                logger.info("No more pending items in queue.")
                break

            in_flight_keys = {(int(row["tmdb_id"]), str(row["content_type"])) for row in batch}

            async def process_candidate(candidate: dict[str, Any]) -> tuple[dict[str, Any], str, Any, str | None]:
                """Fetch and normalize one queued candidate for persistence."""
                tmdb_id = int(candidate["tmdb_id"])
                content_type = str(candidate["content_type"])

                if stop_requested:
                    return (candidate, "interrupted", None, "Worker interrupted")

                async with semaphore:
                    try:
                        item = await pipeline.fetch_single_item(
                            content_type=content_type,
                            tmdb_id=tmdb_id,
                            language=language,
                            cast_limit=cast_limit,
                            apply_quality_gate=True,
                        )
                        return (candidate, "done", item, None)
                    except IngestQualityGateError as exc:
                        return (candidate, "skipped", None, str(exc.reason))
                    except TMDBNotFoundError:
                        return (candidate, "skipped", None, "TMDB 404 Not Found")
                    except TMDBRateLimitError as exc:
                        return (candidate, "failed", None, f"TMDB 429: {exc}")
                    except Exception as exc:
                        return (candidate, "failed", None, str(exc)[:250])

            batch_results = await asyncio.gather(*(process_candidate(row) for row in batch))

            done_items: list[NormalizedCatalogItem] = []
            skipped_entries: list[tuple[dict[str, Any], str]] = []
            failed_entries: list[tuple[dict[str, Any], str]] = []

            for candidate, status, payload, message in batch_results:
                if status == "done" and payload is not None:
                    done_items.append(payload)
                elif status == "skipped":
                    skipped_entries.append((candidate, message or "Unknown skip reason"))
                elif status == "failed":
                    failed_entries.append((candidate, message or "Unknown error"))
                elif status == "interrupted":
                    # Leave in in_flight_keys to be reset in finally block
                    pass

            # Persist catalog items and update queue status
            if done_items:
                catalog_repo.upsert_items(done_items)
                for item in done_items:
                    queue_repo.mark_done(item.tmdb_id, item.content_type)
                    in_flight_keys.discard((item.tmdb_id, item.content_type))

            for candidate, reason in skipped_entries:
                cid = int(candidate["tmdb_id"])
                ctype = str(candidate["content_type"])
                queue_repo.mark_skipped(cid, ctype, reason=reason)
                in_flight_keys.discard((cid, ctype))

            for candidate, err in failed_entries:
                cid = int(candidate["tmdb_id"])
                ctype = str(candidate["content_type"])
                queue_repo.mark_failed(cid, ctype, error=err, max_attempts=5)
                in_flight_keys.discard((cid, ctype))

            batch_count = len(done_items) + len(skipped_entries) + len(failed_entries)
            total_processed += batch_count
            total_done += len(done_items)
            total_skipped += len(skipped_entries)
            total_failed += len(failed_entries)

            elapsed = time.monotonic() - start_time
            rate = total_processed / elapsed if elapsed > 0 else 0
            counts = queue_repo.get_status_counts()
            pending_left = counts.get("pending", 0)
            eta_sec = (pending_left / rate) if rate > 0 else 0
            eta_str = str(datetime.timedelta(seconds=int(eta_sec)))

            logger.info(
                f"Batch completed: +{len(done_items)} done, +{len(skipped_entries)} skipped, +{len(failed_entries)} failed | "
                f"Progress: {total_processed} processed ({total_done} done, {total_skipped} skipped, {total_failed} failed) | "
                f"Rate: {rate:.2f} items/s | Remaining queue: {pending_left} | ETA: {eta_str}"
            )

    finally:
        # Revert any remaining in_flight_keys back to pending
        if in_flight_keys:
            logger.info(f"Reverting {len(in_flight_keys)} in-flight items back to pending...")
            try:
                connection.rollback()
                with connection.cursor() as cur:
                    for tmdb_id, content_type in in_flight_keys:
                        cur.execute(
                            """
                            UPDATE ingest_queue
                            SET status = 'pending',
                                claimed_at = NULL,
                                attempts = GREATEST(0, attempts - 1)
                            WHERE tmdb_id = %s AND content_type = %s AND status = 'in_progress'
                            """,
                            (tmdb_id, content_type),
                        )
                    connection.commit()
                logger.info("In-flight items reverted successfully.")
            except Exception as e:
                logger.warning(f"Could not revert in-flight items: {e}")

        connection.close()

    total_elapsed = time.monotonic() - start_time
    final_rate = total_processed / total_elapsed if total_elapsed > 0 else 0

    return {
        "status": "stopped" if stop_requested else "complete",
        "total_processed": total_processed,
        "done": total_done,
        "skipped": total_skipped,
        "failed": total_failed,
        "elapsed_seconds": round(total_elapsed, 2),
        "items_per_second": round(final_rate, 2),
    }


# -----------------------------------------------------------------------
# Source ingestion
# -----------------------------------------------------------------------

async def run_ingest(
    *,
    content_types: list[str] | None,
    sources: list[str] | None,
    page: int,
    pages: int,
    language: str,
    limit: int | None,
    persist: bool,
) -> dict[str, object]:
    """Ingest catalog source pages and optionally persist normalized items."""
    display_limit = limit if limit is not None else 5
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
        "items": [item.to_dict() for item in items[:display_limit]],
    }


# -----------------------------------------------------------------------
# Entry point
# -----------------------------------------------------------------------

def main() -> None:
    """Run the ingestion CLI."""
    args = parse_args()

    if args.queue:
        try:
            result = asyncio.run(
                run_queue_ingest(
                    limit=args.limit,
                    concurrency=args.concurrency,
                    batch_size=args.batch_size,
                    cast_limit=args.cast_limit,
                    language=args.language,
                    stale_minutes=args.stale_minutes,
                )
            )
            logger.info(f"Queue ingestion finished: {result}")
            print(json.dumps(result, indent=2))
        except (DatabaseConfigError, TMDBClientError, ValueError) as exc:
            logger.error(f"Queue ingest failed: {exc}")
            raise SystemExit(1) from exc
        return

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
    print(json.dumps(rows, indent=2))


if __name__ == "__main__":
    main()
