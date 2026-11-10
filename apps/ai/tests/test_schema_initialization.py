from __future__ import annotations

import os
import tempfile
import unittest
import uuid

import psycopg
from psycopg import sql
from psycopg.rows import dict_row

from app.core.db import validate_test_database
from app.repositories.catalog import CatalogRepository
from app.repositories.ingest_queue import IngestQueueRepository


class SchemaInitializationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db_url = os.getenv("TEST_DB_URL")
        if not db_url:
            raise unittest.SkipTest("TEST_DB_URL not set (skipping schema tests)")
        validate_test_database(db_url)

        cls.conn = psycopg.connect(db_url, row_factory=dict_row)
        cls.schema_name = f"schema_test_{uuid.uuid4().hex[:12]}"
        with cls.conn.cursor() as cur:
            cur.execute("CREATE EXTENSION IF NOT EXISTS vector;")
            cur.execute(
                sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(cls.schema_name))
            )
            cur.execute(
                sql.SQL("SET search_path TO {}, public").format(
                    sql.Identifier(cls.schema_name)
                )
            )
        cls.conn.commit()

    @classmethod
    def tearDownClass(cls):
        with cls.conn.cursor() as cur:
            cur.execute(
                sql.SQL("DROP SCHEMA {} CASCADE").format(
                    sql.Identifier(cls.schema_name)
                )
            )
        cls.conn.commit()
        cls.conn.close()

    def _tables(self) -> set[str]:
        with self.conn.cursor() as cur:
            cur.execute(
                """
                SELECT table_name
                FROM information_schema.tables
                WHERE table_schema = %s
                """,
                (self.schema_name,),
            )
            return {row["table_name"] for row in cur.fetchall()}

    def _initialize_both(self) -> None:
        CatalogRepository(self.conn).init_schema()
        IngestQueueRepository(self.conn).init_schema()

    def test_01_fresh_schema_initializes(self):
        self._initialize_both()

        self.assertTrue(
            {
                "catalog_items",
                "catalog_item_genres",
                "catalog_item_people",
                "catalog_item_keywords",
                "interactions",
                "conversations",
                "ingest_queue",
            }.issubset(self._tables())
        )

    def test_02_repeated_initialization_is_safe(self):
        self._initialize_both()
        self._initialize_both()

        self.assertIn("catalog_items", self._tables())
        self.assertIn("ingest_queue", self._tables())

    def test_03_existing_data_is_preserved(self):
        self._initialize_both()
        tmdb_id = 990000001
        with self.conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO catalog_items (
                    tmdb_id, content_type, title, original_title, overview, adult
                ) VALUES (%s, 'movie', 'Schema Test Movie', 'Schema Test Movie',
                          'Preserve this row', 0)
                ON CONFLICT DO NOTHING
                """,
                (tmdb_id,),
            )
            cur.execute(
                """
                INSERT INTO interactions (user_id, tmdb_id, content_type, action)
                VALUES ('schema-test-user', %s, 'movie', 'like')
                """,
                (tmdb_id,),
            )
            cur.execute(
                """
                INSERT INTO conversations (conversation_id, user_id, role, content)
                VALUES ('schema-test-conversation', 'schema-test-user', 'user', 'hello')
                """
            )
            cur.execute(
                """
                INSERT INTO ingest_queue (tmdb_id, content_type, popularity)
                VALUES (990000002, 'movie', 1.0)
                ON CONFLICT DO NOTHING
                """
            )
        self.conn.commit()

        self._initialize_both()

        with self.conn.cursor() as cur:
            cur.execute(
                "SELECT title FROM catalog_items WHERE tmdb_id = %s AND content_type = 'movie'",
                (tmdb_id,),
            )
            self.assertEqual(cur.fetchone()["title"], "Schema Test Movie")

            cur.execute(
                "SELECT COUNT(*) AS count FROM interactions WHERE user_id = 'schema-test-user'"
            )
            self.assertEqual(cur.fetchone()["count"], 1)

            cur.execute(
                "SELECT COUNT(*) AS count FROM conversations WHERE conversation_id = 'schema-test-conversation'"
            )
            self.assertEqual(cur.fetchone()["count"], 1)

            cur.execute(
                "SELECT COUNT(*) AS count FROM ingest_queue WHERE tmdb_id = 990000002"
            )
            self.assertEqual(cur.fetchone()["count"], 1)

    def test_04_custom_queue_table_name_is_supported(self):
        self._initialize_both()
        custom_table = f"schema_queue_{uuid.uuid4().hex[:8]}"
        try:
            IngestQueueRepository(self.conn, table_name=custom_table).init_schema()

            self.assertIn(custom_table, self._tables())

            with self.conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT indexname
                    FROM pg_indexes
                    WHERE schemaname = %s AND tablename = %s
                    """,
                    (self.schema_name, custom_table),
                )
                indexes = {row["indexname"] for row in cur.fetchall()}
            self.assertIn(f"idx_{custom_table}_status_pop", indexes)
        finally:
            with self.conn.cursor() as cur:
                cur.execute(
                    sql.SQL("DROP TABLE IF EXISTS {}").format(
                        sql.Identifier(custom_table)
                    )
                )
            self.conn.commit()

    def test_05_initialization_is_independent_of_working_directory(self):
        self._initialize_both()
        original_cwd = os.getcwd()
        try:
            with tempfile.TemporaryDirectory() as tmp:
                os.chdir(tmp)
                self._initialize_both()
        finally:
            os.chdir(original_cwd)

        self.assertIn("catalog_items", self._tables())


if __name__ == "__main__":
    unittest.main()
