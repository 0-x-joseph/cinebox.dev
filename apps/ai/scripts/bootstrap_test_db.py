#!/usr/bin/env python3
"""
Bootstraps the dedicated CineBox AI test database and schemas.

Idempotently:
  1. Validates that the target test database ends in '_test' (safety guard).
  2. Connects to PostgreSQL maintenance database ('postgres') and creates
     the test database if it does not already exist.
  3. Connects to the test database and enables the 'vector' extension.
  4. Initializes all required schemas (catalog, interactions, conversations,
     and ingest_queue).
"""

from __future__ import annotations

import argparse
import os
import sys
import urllib.parse

import psycopg
from psycopg.rows import dict_row

from app.core.config import Settings
from app.core.db import apply_connection_settings, validate_test_database
from app.repositories.catalog import CatalogRepository

DEFAULT_TEST_DB_URL = "postgresql://postgres:postgres@ai-db:5432/cinebox_ai_test"


# -----------------------------------------------------------------------
# Bootstrap
# -----------------------------------------------------------------------

def bootstrap_test_database(test_db_url: str) -> None:
    """Create the dedicated test database and initialize its schema."""
    # 1. Enforce safety guard
    validate_test_database(test_db_url)

    parsed = urllib.parse.urlparse(test_db_url)
    target_dbname = parsed.path.lstrip("/")
    if "?" in target_dbname:
        target_dbname = target_dbname.split("?")[0]

    # Build maintenance DB URL (connecting to 'postgres' db)
    maint_url = urllib.parse.urlunparse(
        parsed._replace(path="/postgres")
    )

    print(f"Ensuring test database '{target_dbname}' exists...")

    # 2. Connect to maintenance db with autocommit to create database
    try:
        with psycopg.connect(maint_url, autocommit=True) as maint_conn:
            with maint_conn.cursor() as cur:
                cur.execute(
                    "SELECT 1 FROM pg_database WHERE datname = %s",
                    (target_dbname,),
                )
                if not cur.fetchone():
                    print(f"Creating database '{target_dbname}'...")
                    cur.execute(f'CREATE DATABASE "{target_dbname}"')
                else:
                    print(f"Database '{target_dbname}' already exists.")
    except Exception as e:
        print(f"Error checking/creating database '{target_dbname}': {e}", file=sys.stderr)
        raise

    # 3. Connect to target test db and initialize extension + schemas
    print(f"Initializing schemas and extensions on '{target_dbname}'...")
    settings = Settings(
        database_url=test_db_url,
        hnsw_ef_search=100,
        hnsw_iterative_scan="relaxed_order",
    )

    with psycopg.connect(test_db_url, autocommit=True, row_factory=dict_row) as conn:
        apply_connection_settings(conn, settings)

        # Vector extension
        with conn.cursor() as cur:
            cur.execute("CREATE EXTENSION IF NOT EXISTS vector;")

        # Catalog, interactions, and conversation tables
        catalog_repo = CatalogRepository(conn)
        catalog_repo.init_schema()

        # Ingest queue table and indexes
        with conn.cursor() as cur:
            cur.execute("""
                CREATE TABLE IF NOT EXISTS ingest_queue (
                    tmdb_id BIGINT NOT NULL,
                    content_type VARCHAR(10) NOT NULL CHECK (content_type IN ('movie', 'tv')),
                    popularity REAL NOT NULL DEFAULT 0.0,
                    status VARCHAR(20) NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'in_progress', 'done', 'skipped', 'failed')),
                    attempts INTEGER NOT NULL DEFAULT 0,
                    last_error TEXT,
                    skip_reason TEXT,
                    enqueued_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    claimed_at TIMESTAMP WITH TIME ZONE,
                    processed_at TIMESTAMP WITH TIME ZONE,
                    PRIMARY KEY (tmdb_id, content_type)
                );

                CREATE INDEX IF NOT EXISTS idx_ingest_queue_status_pop
                    ON ingest_queue (status, popularity DESC);
            """)

    print(f"Successfully bootstrapped test database '{target_dbname}'.")


# -----------------------------------------------------------------------
# Entry point
# -----------------------------------------------------------------------

def main() -> None:
    """Run the test-database bootstrap CLI."""
    parser = argparse.ArgumentParser(
        description="Bootstrap test database and schemas for CineBox AI."
    )
    parser.add_argument(
        "--db-url",
        default=os.getenv("TEST_DB_URL", DEFAULT_TEST_DB_URL),
        help=f"Target test database URL (default: {DEFAULT_TEST_DB_URL})",
    )
    args = parser.parse_args()

    try:
        bootstrap_test_database(args.db_url)
    except Exception as e:
        print(f"Test database bootstrap failed: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
