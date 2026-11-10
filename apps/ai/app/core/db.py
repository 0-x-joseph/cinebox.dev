"""PostgreSQL pooling, connection setup and test-database validation."""

from __future__ import annotations

import logging
import threading
import time

import psycopg
from psycopg.rows import dict_row

from app.core.config import Settings

logger = logging.getLogger("cinebox.db")


try:
    from psycopg_pool import ConnectionPool
except ImportError:
    ConnectionPool = None


class DatabaseConfigError(ValueError):
    """Raised when the database configuration is invalid."""


# -----------------------------------------------------------------------
# Connection wrapper
# -----------------------------------------------------------------------

class PooledConnectionWrapper:
    """Proxy around psycopg connection to return it to the pool on close()."""

    def __init__(self, conn: psycopg.Connection, pool: ConnectionPool) -> None:
        self._conn = conn
        self._pool = pool
        self._returned = False

    def close(self) -> None:
        """Return the wrapped connection to its pool exactly once."""
        if not self._returned:
            self._returned = True
            try:
                self._pool.putconn(self._conn)
            except Exception:
                pass

    def __enter__(self) -> psycopg.Connection:
        return self._conn

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()

    def __getattr__(self, name: str):
        return getattr(self._conn, name)


_POOL: ConnectionPool | None = None
_POOL_LOCK = threading.Lock()


# -----------------------------------------------------------------------
# Pool
# -----------------------------------------------------------------------

def get_connection_pool(settings: Settings) -> ConnectionPool | None:
    """Return or initialize the singleton connection pool if psycopg_pool is available."""
    global _POOL
    if ConnectionPool is None:
        return None
    with _POOL_LOCK:
        if _POOL is None or getattr(_POOL, "closed", False):
            try:
                _POOL = ConnectionPool(
                    settings.database_url,
                    min_size=2,
                    max_size=10,
                    kwargs={"row_factory": dict_row},
                    open=True,
                )
                logger.info(
                    "Database connection pool initialized",
                    extra={"db.pool.min_size": 2, "db.pool.max_size": 10},
                )
            except Exception as e:
                logger.warning(
                    f"Could not initialize connection pool: {e}. Falling back to unpooled connections.",
                    extra={"db.pool.initialized": False, "error.type": type(e).__name__},
                )
                return None
        return _POOL


def close_connection_pool() -> None:
    """Gracefully close the global connection pool."""
    global _POOL
    with _POOL_LOCK:
        if _POOL is not None and not getattr(_POOL, "closed", False):
            try:
                _POOL.close()
            except Exception:
                pass
            _POOL = None


# -----------------------------------------------------------------------
# Connection setup
# -----------------------------------------------------------------------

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


# -----------------------------------------------------------------------
# Connection access
# -----------------------------------------------------------------------

def get_postgres_connection(settings: Settings) -> psycopg.Connection:
    """Check out a pooled connection, falling back to a direct connection."""
    database_url = settings.database_url
    prefix = "postgresql://"
    if not database_url.startswith(prefix):
        raise DatabaseConfigError("database_url must use postgresql://")

    pool = get_connection_pool(settings)
    if pool is not None:
        checkout_start = time.perf_counter()
        try:
            conn = pool.getconn()
            apply_connection_settings(conn, settings)
            wait_ms = round((time.perf_counter() - checkout_start) * 1000, 2)
            if wait_ms >= 50:
                # Only surface real pool contention; a fast checkout is not interesting.
                try:
                    pool_size = pool.get_stats().pool_size
                except Exception:
                    pool_size = None
                logger.info(
                    "Slow connection pool checkout",
                    extra={"db.pool.wait_ms": wait_ms, "db.pool.size": pool_size},
                )
            return PooledConnectionWrapper(conn, pool)
        except Exception as e:
            logger.warning(
                f"Failed to get connection from pool: {e}. Falling back to direct connection.",
                extra={
                    "db.pool.fallback": True,
                    "db.pool.wait_ms": round((time.perf_counter() - checkout_start) * 1000, 2),
                    "error.type": type(e).__name__,
                },
            )

    connection = psycopg.connect(database_url, row_factory=dict_row)
    apply_connection_settings(connection, settings)
    return connection


# -----------------------------------------------------------------------
# Test database validation
# -----------------------------------------------------------------------

def validate_test_database(db_url_or_conn: str | psycopg.Connection) -> str:
    """
    Guard against accidental execution of destructive DB integration tests
    against production or non-test databases. Refuses to proceed unless target
    database name ends in '_test' (e.g. 'cinebox_ai_test').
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
            f"Target database name must end in '_test' (e.g. 'cinebox_ai_test')."
        )
    return dbname

