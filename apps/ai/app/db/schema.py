"""Schema initialization loaded from SQL baselines."""

from __future__ import annotations

from pathlib import Path

import psycopg
from psycopg import sql

SQL_DIR = Path(__file__).resolve().parent / "sql"


def _read_sql(filename: str) -> str:
    """Read one SQL baseline from the package directory."""
    return (SQL_DIR / filename).read_text(encoding="utf-8")


def initialize_catalog_schema(connection: psycopg.Connection) -> None:
    """Create or reconcile the catalog and user-state schema."""
    connection.execute(_read_sql("000_core_baseline.sql"))


def initialize_ingest_queue_schema(
    connection: psycopg.Connection,
    table_name: str = "ingest_queue",
) -> None:
    """Create the ingestion queue table and its status index."""
    if not table_name.isidentifier():
        raise ValueError(f"Invalid table name: {table_name}")

    # The repository addresses this table without quoting, so PostgreSQL folds
    # the name to lower case. Normalise it here to keep that behaviour.
    normalized = table_name.lower()
    statement = sql.SQL(_read_sql("001_ingest_queue_baseline.sql")).format(
        table=sql.Identifier(normalized),
        index=sql.Identifier(f"idx_{normalized}_status_pop"),
    )
    with connection.cursor() as cur:
        cur.execute(statement)
