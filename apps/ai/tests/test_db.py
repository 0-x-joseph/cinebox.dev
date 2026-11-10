from __future__ import annotations

import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import MagicMock, patch

import psycopg

from app.core.config import Settings
from app.core.db import (
    DatabaseConfigError,
    apply_connection_settings,
    get_postgres_connection,
)


class DatabaseTests(unittest.TestCase):
    def test_get_postgres_connection_rejects_non_postgres_urls(self) -> None:
        settings = Settings(database_url="sqlite:///test.db")

        with self.assertRaises(DatabaseConfigError):
            get_postgres_connection(settings)

    def test_apply_connection_settings_success(self) -> None:
        mock_cursor = MagicMock()
        mock_conn = MagicMock()
        mock_conn.cursor.return_value.__enter__.return_value = mock_cursor
        mock_conn.transaction.return_value.__enter__.return_value = None

        settings = Settings(hnsw_ef_search=120, hnsw_iterative_scan="relaxed_order")
        apply_connection_settings(mock_conn, settings)

        mock_cursor.execute.assert_any_call("SET hnsw.ef_search = 120;")
        mock_cursor.execute.assert_any_call("SET hnsw.iterative_scan = 'relaxed_order';")

    def test_apply_connection_settings_handles_iterative_scan_unsupported(self) -> None:
        mock_cursor = MagicMock()
        mock_conn = MagicMock()
        mock_conn.cursor.return_value.__enter__.return_value = mock_cursor

        def execute_side_effect(sql: str) -> None:
            if "iterative_scan" in sql:
                raise psycopg.ProgrammingError('unrecognized configuration parameter "hnsw.iterative_scan"')

        mock_cursor.execute.side_effect = execute_side_effect
        mock_conn.transaction.return_value.__enter__.return_value = None

        settings = Settings(hnsw_ef_search=100, hnsw_iterative_scan="relaxed_order")
        # Should gracefully skip without raising
        apply_connection_settings(mock_conn, settings)

        mock_cursor.execute.assert_any_call("SET hnsw.ef_search = 100;")

    def test_connection_pool_is_initialized_once_under_concurrency(self) -> None:
        import app.core.db as db_module

        created: list[object] = []

        class FakePool:
            closed = False

            def __init__(self, *args, **kwargs) -> None:
                created.append(self)
                time.sleep(0.1)

            def close(self) -> None:
                self.closed = True

        old_pool = db_module._POOL
        db_module._POOL = None
        barrier = threading.Barrier(8)
        try:
            with (
                patch.object(db_module, "ConnectionPool", FakePool),
                ThreadPoolExecutor(max_workers=8) as executor,
            ):
                def get_pool(_: int):
                    barrier.wait()
                    return db_module.get_connection_pool(Settings())

                pools = list(executor.map(get_pool, range(8)))
        finally:
            db_module._POOL = old_pool

        self.assertEqual(len(created), 1)
        self.assertTrue(all(pool is pools[0] for pool in pools))

    def test_live_postgres_connection_applies_settings(self) -> None:
        settings = Settings()
        try:
            conn = get_postgres_connection(settings)
        except Exception:
            self.skipTest("Database not reachable in test environment")
        try:
            with conn.cursor() as cur:
                cur.execute("SHOW hnsw.ef_search;")
                ef = cur.fetchone()["hnsw.ef_search"]
                self.assertEqual(ef, str(settings.hnsw_ef_search))
                cur.execute("SHOW hnsw.iterative_scan;")
                scan = cur.fetchone()["hnsw.iterative_scan"]
                self.assertEqual(scan, settings.hnsw_iterative_scan)
        finally:
            conn.close()

    def test_validate_test_database_accepts_test_db(self) -> None:
        from app.core.db import validate_test_database
        self.assertEqual(
            validate_test_database("postgresql://postgres:postgres@localhost:5432/cinebox_ai_test"),
            "cinebox_ai_test"
        )
        self.assertEqual(
            validate_test_database("postgresql://ai-db:5432/app_staging_test?sslmode=disable"),
            "app_staging_test"
        )

    def test_validate_test_database_rejects_non_test_db(self) -> None:
        from app.core.db import validate_test_database
        non_test_urls = [
            "postgresql://postgres:postgres@localhost:5432/cinebox_ai",
            "postgresql://postgres:postgres@localhost:5432/postgres",
            "postgresql://postgres:postgres@localhost:5432/production",
        ]
        for url in non_test_urls:
            with self.assertRaises(DatabaseConfigError) as ctx:
                validate_test_database(url)
            self.assertIn("refuse to run against database", str(ctx.exception))
            self.assertIn("must end in '_test'", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
