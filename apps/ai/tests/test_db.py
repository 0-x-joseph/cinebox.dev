from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from unittest.mock import MagicMock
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


if __name__ == "__main__":
    unittest.main()
