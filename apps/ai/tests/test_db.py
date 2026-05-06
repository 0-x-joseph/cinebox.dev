from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from app.core.config import Settings
from app.core.db import DatabaseConfigError, get_sqlite_connection


class DatabaseTests(unittest.TestCase):
    def test_get_sqlite_connection_rejects_non_sqlite_urls(self) -> None:
        settings = Settings(database_url="postgres://localhost/test")

        with self.assertRaises(DatabaseConfigError):
            get_sqlite_connection(settings)

    def test_get_sqlite_connection_creates_parent_directory(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            db_path = Path(temp_dir) / "nested" / "catalog.db"
            settings = Settings(database_url=f"sqlite:///{db_path}")

            connection = get_sqlite_connection(settings)
            connection.close()

            self.assertTrue(db_path.parent.exists())


if __name__ == "__main__":
    unittest.main()
