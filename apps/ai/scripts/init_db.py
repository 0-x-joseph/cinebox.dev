"""Initialize the catalog and ingestion queue schemas."""

from __future__ import annotations

from app.core.config import get_settings
from app.core.db import get_postgres_connection
from app.repositories.catalog import CatalogRepository
from app.repositories.ingest_queue import IngestQueueRepository


def main() -> None:
    """Create or reconcile both schemas on the configured database."""
    settings = get_settings()
    connection = get_postgres_connection(settings)
    try:
        CatalogRepository(connection).init_schema()
        IngestQueueRepository(connection).init_schema()
    finally:
        connection.close()


if __name__ == "__main__":
    main()
