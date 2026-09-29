from __future__ import annotations

import logging

import psycopg
from psycopg.rows import dict_row

from app.core.config import Settings

logger = logging.getLogger("cinesphere.db")


class DatabaseConfigError(ValueError):
    """Raised when the database configuration is invalid."""


def apply_connection_settings(connection: psycopg.Connection, settings: Settings) -> None:
    """Apply connection-level HNSW search tuning to a postgres connection."""
    with connection.cursor() as cur:
        if settings.hnsw_ef_search is not None:
            try:
                cur.execute(f"SET hnsw.ef_search = {int(settings.hnsw_ef_search)};")
            except psycopg.Error as e:
                logger.warning(f"Failed to set hnsw.ef_search: {e}")

        if settings.hnsw_iterative_scan:
            try:
                with connection.transaction():
                    cur.execute(f"SET hnsw.iterative_scan = '{settings.hnsw_iterative_scan}';")
            except psycopg.Error as e:
                # If pgvector does not support iterative_scan (< 0.8), skip without failing
                logger.info(f"Skipping hnsw.iterative_scan setting (not supported): {e}")


def get_postgres_connection(settings: Settings) -> psycopg.Connection:
    database_url = settings.database_url
    prefix = "postgresql://"
    if not database_url.startswith(prefix):
        raise DatabaseConfigError("database_url must use postgresql://")

    connection = psycopg.connect(database_url, row_factory=dict_row)
    apply_connection_settings(connection, settings)
    return connection
