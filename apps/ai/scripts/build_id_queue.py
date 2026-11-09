#!/usr/bin/env python3
"""Build candidate ingestion queue from TMDB daily export files.

Downloads the official TMDB daily exports (gzipped JSON-lines), filters out
adult titles and titles already present in the catalog or queue, sorts by popularity,
and populates the `ingest_queue` table with the top candidates.

Usage:
    python scripts/build_id_queue.py --dry-run
    python scripts/build_id_queue.py --movies 16000 --tv 12000
"""
from __future__ import annotations

import argparse
import datetime
import gzip
import json
import logging
import os
import sys
import urllib.error
import urllib.request
from typing import Any, Generator

import psycopg

from app.repositories.ingest_queue import IngestQueueRepository

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("cinebox.build_queue")

DEFAULT_DATABASE_URL = os.environ.get(
    "DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/cinebox_ai"
)
EXPORTS_BASE_URL = "http://files.tmdb.org/p/exports"


# -----------------------------------------------------------------------
# Export sources
# -----------------------------------------------------------------------

def resolve_export_url(
    content_type: str, start_date: datetime.date | None = None, max_fallback_days: int = 7
) -> tuple[str, str]:
    """Finds the most recent published TMDB export file URL by falling back day-by-day."""
    prefix = "movie_ids" if content_type == "movie" else "tv_series_ids"
    base_date = start_date or datetime.datetime.now(datetime.timezone.utc).date()

    for offset in range(max_fallback_days + 1):
        check_date = base_date - datetime.timedelta(days=offset)
        date_str = check_date.strftime("%m_%d_%Y")
        url = f"{EXPORTS_BASE_URL}/{prefix}_{date_str}.json.gz"
        req = urllib.request.Request(
            url, method="HEAD", headers={"User-Agent": "CineBox-BuildQueue/1.0"}
        )
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:  # nosec B310
                if resp.status == 200:
                    logger.info("Found valid %s export file for date %s: %s", content_type, date_str, url)
                    return url, date_str
        except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError):
            logger.debug("Export not available for date %s (%s)", date_str, url)
            continue

    raise RuntimeError(
        f"Unable to find published TMDB {content_type} export file within {max_fallback_days} days of {base_date}"
    )


def stream_export_records(url_or_file: str) -> Generator[dict[str, Any], None, None]:
    """Streams JSON records line-by-line from a gzipped URL or local file path."""
    if url_or_file.startswith("http://") or url_or_file.startswith("https://"):
        req = urllib.request.Request(
            url_or_file, headers={"User-Agent": "CineBox-BuildQueue/1.0"}
        )
        with urllib.request.urlopen(req, timeout=60) as resp:  # nosec B310
            with gzip.GzipFile(fileobj=resp) as gz:
                for line in gz:
                    line = line.strip()
                    if line:
                        yield json.loads(line)
    else:
        # Local file (useful for unit testing with fixtures)
        opener = gzip.open(url_or_file, "rt", encoding="utf-8") if url_or_file.endswith(".gz") else open(url_or_file, "rt", encoding="utf-8")
        with opener as f:
            for line in f:
                line = line.strip()
                if line:
                    yield json.loads(line)


# -----------------------------------------------------------------------
# Catalog and queue state
# -----------------------------------------------------------------------

def get_existing_catalog_ids(conn: psycopg.Connection, content_type: str) -> set[int]:
    """Returns the set of tmdb_ids already present in the catalog."""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT tmdb_id FROM catalog_items WHERE content_type = %s", (content_type,)
        )
        return {r[0] if not isinstance(r, dict) else r["tmdb_id"] for r in cur.fetchall()}


def get_existing_queue_ids(conn: psycopg.Connection, content_type: str) -> set[int]:
    """Returns the set of tmdb_ids already queued."""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT tmdb_id FROM ingest_queue WHERE content_type = %s", (content_type,)
        )
        return {r[0] if not isinstance(r, dict) else r["tmdb_id"] for r in cur.fetchall()}


# -----------------------------------------------------------------------
# Processing
# -----------------------------------------------------------------------

def process_content_type(
    conn: psycopg.Connection | None,
    content_type: str,
    target_count: int,
    min_popularity: float = 0.0,
    source_url_or_file: str | None = None,
    target_date: datetime.date | None = None,
    dry_run: bool = False,
) -> dict[str, int]:
    """Downloads export, filters candidates, and enqueues top popularity-ranked titles."""
    if not source_url_or_file:
        source_url_or_file, _date_used = resolve_export_url(content_type, target_date)
    else:
        _date_used = "custom"

    logger.info(
        "Processing %s export (target: %d, min_popularity: %.2f) from %s...",
        content_type,
        target_count,
        min_popularity,
        source_url_or_file,
    )

    catalog_ids = get_existing_catalog_ids(conn, content_type) if conn else set()
    queue_ids = get_existing_queue_ids(conn, content_type) if conn else set()

    total_read = 0
    dropped_adult = 0
    dropped_catalog = 0
    dropped_queued = 0
    dropped_popularity = 0
    candidates = []

    for item in stream_export_records(source_url_or_file):
        total_read += 1
        if item.get("adult", False):
            dropped_adult += 1
            continue

        tmdb_id = item.get("id")
        if not tmdb_id:
            continue

        if tmdb_id in catalog_ids:
            dropped_catalog += 1
            continue

        if tmdb_id in queue_ids:
            dropped_queued += 1
            continue

        popularity = float(item.get("popularity", 0.0))
        if popularity < min_popularity:
            dropped_popularity += 1
            continue

        candidates.append({
            "tmdb_id": tmdb_id,
            "content_type": content_type,
            "popularity": popularity,
        })

    # Sort candidates by popularity descending to pick the best metadata quality
    candidates.sort(key=lambda x: x["popularity"], reverse=True)
    selected = candidates[:target_count]

    enqueued_count = 0
    if not dry_run and conn and selected:
        repo = IngestQueueRepository(conn)
        enqueued_count = repo.enqueue_candidates(selected)

    stats = {
        "total_read": total_read,
        "dropped_adult": dropped_adult,
        "dropped_existing_catalog": dropped_catalog,
        "dropped_already_queued": dropped_queued,
        "dropped_low_popularity": dropped_popularity,
        "valid_candidates_found": len(candidates),
        "selected_for_queue": len(selected),
        "enqueued": enqueued_count,
    }

    logger.info(
        "%s Summary: Read=%d, AdultFiltered=%d, CatalogFiltered=%d, AlreadyQueued=%d, "
        "CandidatesPool=%d, Selected=%d, Enqueued=%d (dry_run=%s)",
        content_type.upper(),
        stats["total_read"],
        stats["dropped_adult"],
        stats["dropped_existing_catalog"],
        stats["dropped_already_queued"],
        stats["valid_candidates_found"],
        stats["selected_for_queue"],
        stats["enqueued"],
        dry_run,
    )
    return stats


# -----------------------------------------------------------------------
# Entry point
# -----------------------------------------------------------------------

def main() -> int:
    """Run the queue-builder CLI."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database-url", default=DEFAULT_DATABASE_URL, help="PostgreSQL connection string")
    parser.add_argument("--movies", type=int, default=16000, help="Number of movie candidates to queue")
    parser.add_argument("--tv", type=int, default=12000, help="Number of TV series candidates to queue")
    parser.add_argument("--min-popularity", type=float, default=0.0, help="Minimum popularity threshold")
    parser.add_argument("--date", type=str, default=None, help="Target export date (MM_DD_YYYY format)")
    parser.add_argument("--dry-run", action="store_true", help="Inspect candidate counts without writing to database")
    args = parser.parse_args()

    parsed_date = None
    if args.date:
        try:
            parsed_date = datetime.datetime.strptime(args.date, "%m_%d_%Y").date()
        except ValueError:
            logger.error("Invalid date format: %s. Expected MM_DD_YYYY", args.date)
            return 1

    conn = None
    if not args.dry_run or args.database_url:
        try:
            conn = psycopg.connect(args.database_url, autocommit=False)
        except Exception as e:
            logger.error("Could not connect to database: %s", e)
            return 1

    try:
        movie_stats = process_content_type(
            conn=conn,
            content_type="movie",
            target_count=args.movies,
            min_popularity=args.min_popularity,
            target_date=parsed_date,
            dry_run=args.dry_run,
        )

        tv_stats = process_content_type(
            conn=conn,
            content_type="tv",
            target_count=args.tv,
            min_popularity=args.min_popularity,
            target_date=parsed_date,
            dry_run=args.dry_run,
        )

        total_enqueued = movie_stats["enqueued"] + tv_stats["enqueued"]
        total_selected = movie_stats["selected_for_queue"] + tv_stats["selected_for_queue"]
        print("\n" + "=" * 60)
        print(f"Queue Build Complete {'(DRY RUN - No rows written)' if args.dry_run else ''}")
        print(f"Movies: {movie_stats['selected_for_queue']} selected (Read {movie_stats['total_read']})")
        print(f"TV:     {tv_stats['selected_for_queue']} selected (Read {tv_stats['total_read']})")
        print(f"Total Enqueued: {total_enqueued if not args.dry_run else total_selected}")
        print("=" * 60 + "\n")
        return 0
    finally:
        if conn:
            conn.close()


if __name__ == "__main__":
    sys.exit(main())
