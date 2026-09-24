from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from app.core.config import Settings
from app.core.db import DatabaseConfigError, get_postgres_connection


class DatabaseTests(unittest.TestCase):
    def test_get_postgres_connection_rejects_non_postgres_urls(self) -> None:
        settings = Settings(database_url="sqlite:///test.db")

        with self.assertRaises(DatabaseConfigError):
            get_postgres_connection(settings)


if __name__ == "__main__":
    unittest.main()
