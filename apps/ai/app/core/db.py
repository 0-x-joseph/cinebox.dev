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


def validate_test_database(db_url_or_conn: str | psycopg.Connection) -> str:
    """
    Guard against accidental execution of destructive DB integration tests
    against production or non-test databases. Refuses to proceed unless target
    database name ends in '_test' (e.g. 'cinesphere_ai_test').
    """
    if isinstance(db_url_or_conn, str):
        from urllib.parse import urlparse
        parsed = urlparse(db_url_or_conn)
        dbname = parsed.path.lstrip("/")
        if "?" in dbname:
            dbname = dbname.split("?")[0]
    elif hasattr(db_url_or_conn, "info") and hasattr(db_url_or_conn.info, "dbname"):
        dbname = db_url_or_conn.info.dbname
    else:
        dbname = str(db_url_or_conn)

    if not dbname or not dbname.endswith("_test"):
        raise DatabaseConfigError(
            f"Destructive DB integration tests refuse to run against database '{dbname}'. "
            f"Target database name must end in '_test' (e.g. 'cinesphere_ai_test')."
        )
    return dbname

