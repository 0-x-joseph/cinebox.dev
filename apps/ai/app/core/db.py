from __future__ import annotations

import psycopg
from psycopg.rows import dict_row

from app.core.config import Settings


class DatabaseConfigError(ValueError):
    """Raised when the database configuration is invalid."""


def get_postgres_connection(settings: Settings) -> psycopg.Connection:
    database_url = settings.database_url
    prefix = "postgresql://"
    if not database_url.startswith(prefix):
        raise DatabaseConfigError("database_url must use postgresql://")

    connection = psycopg.connect(database_url, row_factory=dict_row)
    return connection
