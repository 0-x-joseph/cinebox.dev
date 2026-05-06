from __future__ import annotations

import sqlite3
from pathlib import Path

from app.core.config import Settings


class DatabaseConfigError(ValueError):
    """Raised when the database configuration is invalid."""


def get_sqlite_connection(settings: Settings) -> sqlite3.Connection:
    database_url = settings.database_url
    prefix = "sqlite:///"
    if not database_url.startswith(prefix):
        raise DatabaseConfigError("database_url must use sqlite:/// for the bootstrap phase")

    database_path = database_url.removeprefix(prefix)
    path = Path(database_path)
    path.parent.mkdir(parents=True, exist_ok=True)

    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    return connection
