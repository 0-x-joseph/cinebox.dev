from __future__ import annotations

import os
import threading
import unittest

import psycopg
from psycopg.rows import dict_row

from app.core.db import validate_test_database
from app.pipelines.ingest_catalog import (
    NormalizedCatalogItem,
    NormalizedKeyword,
    NormalizedPerson,
)
from app.repositories.catalog import CatalogRepository
from app.repositories.ingest_queue import IngestQueueRepository


class ConcurrentRepositoryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db_url = os.getenv("TEST_DB_URL")
        if not db_url:
            raise unittest.SkipTest("TEST_DB_URL not set (skipping concurrency tests)")
        validate_test_database(db_url)
        cls.db_url = db_url
        cls.conn = psycopg.connect(db_url, row_factory=dict_row)
        CatalogRepository(cls.conn).init_schema()
        IngestQueueRepository(cls.conn).init_schema()

    @classmethod
    def tearDownClass(cls):
        cls.conn.close()

    def _connection(self) -> psycopg.Connection:
        return psycopg.connect(self.db_url, row_factory=dict_row)

    def _run_concurrently(self, first, second):
        barrier = threading.Barrier(2)
        results: list = []
        errors: list[BaseException] = []

        def run(fn) -> None:
            conn = self._connection()
            try:
                barrier.wait()
                results.append(fn(conn))
            except BaseException as exc:  # pragma: no cover - surfaced below
                errors.append(exc)
            finally:
                conn.close()

        threads = [
            threading.Thread(target=run, args=(first,)),
            threading.Thread(target=run, args=(second,)),
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=10)

        if errors:
            raise errors[0]
        return results

    @staticmethod
    def _item(
        tmdb_id: int,
        *,
        genres: list[int],
        person_id: int,
        person_name: str,
        keyword_id: int,
        keyword: str,
    ) -> NormalizedCatalogItem:
        return NormalizedCatalogItem(
            tmdb_id=tmdb_id,
            content_type="movie",
            title="Concurrent Test",
            original_title="Concurrent Test",
            overview="A test item inserted by two concurrent writers.",
            original_language="en",
            release_date="2026-01-01",
            vote_average=7.0,
            vote_count=10,
            popularity=1.0,
            adult=False,
            poster_path=None,
            backdrop_path=None,
            genre_ids=genres,
            people=[
                NormalizedPerson(
                    person_tmdb_id=person_id,
                    person_name=person_name,
                    role_type="cast",
                    character_name=None,
                    credit_order=0,
                )
            ],
            keywords=[
                NormalizedKeyword(
                    keyword_tmdb_id=keyword_id,
                    keyword_name=keyword,
                )
            ],
        )

    def _delete_item(self, tmdb_id: int) -> None:
        self.conn.execute(
            "DELETE FROM catalog_items WHERE tmdb_id = %s AND content_type = 'movie'",
            (tmdb_id,),
        )
        self.conn.commit()

    def test_concurrent_jit_inserts_merge_child_rows(self):
        tmdb_id = 990100001
        self._delete_item(tmdb_id)
        try:
            self._run_concurrently(
                lambda conn: CatalogRepository(conn).insert_jit_full_item(
                    self._item(
                        tmdb_id,
                        genres=[18],
                        person_id=990000001,
                        person_name="Alice Example",
                        keyword_id=880000001,
                        keyword="first",
                    ),
                    text_document="first",
                    text_embedding=None,
                ),
                lambda conn: CatalogRepository(conn).insert_jit_full_item(
                    self._item(
                        tmdb_id,
                        genres=[35],
                        person_id=990000002,
                        person_name="Bob Example",
                        keyword_id=880000002,
                        keyword="second",
                    ),
                    text_document="second",
                    text_embedding=None,
                ),
            )

            with self.conn.cursor() as cur:
                cur.execute(
                    "SELECT COUNT(*) AS count FROM catalog_items WHERE tmdb_id = %s",
                    (tmdb_id,),
                )
                self.assertEqual(cur.fetchone()["count"], 1)

                cur.execute(
                    "SELECT genre_id FROM catalog_item_genres WHERE catalog_tmdb_id = %s",
                    (tmdb_id,),
                )
                self.assertEqual({r["genre_id"] for r in cur.fetchall()}, {18, 35})

                cur.execute(
                    "SELECT person_name FROM catalog_item_people WHERE catalog_tmdb_id = %s",
                    (tmdb_id,),
                )
                self.assertEqual(
                    {r["person_name"] for r in cur.fetchall()},
                    {"Alice Example", "Bob Example"},
                )

                cur.execute(
                    "SELECT keyword_name FROM catalog_item_keywords WHERE catalog_tmdb_id = %s",
                    (tmdb_id,),
                )
                self.assertEqual(
                    {r["keyword_name"] for r in cur.fetchall()},
                    {"first", "second"},
                )
        finally:
            self._delete_item(tmdb_id)

    def test_concurrent_queue_claims_are_disjoint(self):
        ids = list(range(990200001, 990200011))
        with self.conn.cursor() as cur:
            cur.execute(
                "DELETE FROM ingest_queue WHERE tmdb_id = ANY(%s)",
                (ids,),
            )
        self.conn.commit()
        try:
            repo = IngestQueueRepository(self.conn)
            repo.enqueue_candidates(
                [
                    {"tmdb_id": tmdb_id, "content_type": "movie", "popularity": tmdb_id}
                    for tmdb_id in ids
                ]
            )

            results = self._run_concurrently(
                lambda conn: IngestQueueRepository(conn).claim_next_batch(limit=5),
                lambda conn: IngestQueueRepository(conn).claim_next_batch(limit=5),
            )
            claimed_a = {(r["tmdb_id"], r["content_type"]) for r in results[0]}
            claimed_b = {(r["tmdb_id"], r["content_type"]) for r in results[1]}

            self.assertEqual(len(claimed_a), 5)
            self.assertEqual(len(claimed_b), 5)
            self.assertFalse(claimed_a & claimed_b)
            self.assertEqual(
                claimed_a | claimed_b, {(tmdb_id, "movie") for tmdb_id in ids}
            )
        finally:
            with self.conn.cursor() as cur:
                cur.execute(
                    "DELETE FROM ingest_queue WHERE tmdb_id = ANY(%s)",
                    (ids,),
                )
            self.conn.commit()

    def test_concurrent_poster_updates_leave_one_complete_vector(self):
        tmdb_id = 990300001
        self._delete_item(tmdb_id)
        try:
            CatalogRepository(self.conn).upsert_items(
                [
                    NormalizedCatalogItem(
                        tmdb_id=tmdb_id,
                        content_type="movie",
                        title="Poster Race",
                        original_title="Poster Race",
                        overview="Poster embedding race test.",
                        original_language="en",
                        release_date="2026-01-01",
                        vote_average=7.0,
                        vote_count=10,
                        popularity=1.0,
                        adult=False,
                        poster_path="/poster.jpg",
                        backdrop_path=None,
                        genre_ids=[],
                        people=[],
                        keywords=[],
                    )
                ]
            )

            self._run_concurrently(
                lambda conn: CatalogRepository(conn).update_poster_embedding(
                    tmdb_id, "movie", [0.1] * 512
                ),
                lambda conn: CatalogRepository(conn).update_poster_embedding(
                    tmdb_id, "movie", [0.2] * 512
                ),
            )

            with self.conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT poster_embedding IS NOT NULL AS has_embedding,
                           poster_embedding_version,
                           poster_embedding_error
                    FROM catalog_items
                    WHERE tmdb_id = %s AND content_type = 'movie'
                    """,
                    (tmdb_id,),
                )
                row = cur.fetchone()
            self.assertTrue(row["has_embedding"])
            self.assertEqual(row["poster_embedding_version"], 1)
            self.assertIsNone(row["poster_embedding_error"])
        finally:
            self._delete_item(tmdb_id)

    def test_concurrent_independent_catalog_writes_both_persist(self):
        ids = [990400001, 990400002]
        for tmdb_id in ids:
            self._delete_item(tmdb_id)
        try:
            self._run_concurrently(
                lambda conn: CatalogRepository(conn).upsert_items(
                    [
                        self._item(
                            ids[0],
                            genres=[18],
                            person_id=990400011,
                            person_name="A",
                            keyword_id=880400011,
                            keyword="a",
                        )
                    ]
                ),
                lambda conn: CatalogRepository(conn).upsert_items(
                    [
                        self._item(
                            ids[1],
                            genres=[35],
                            person_id=990400012,
                            person_name="B",
                            keyword_id=880400012,
                            keyword="b",
                        )
                    ]
                ),
            )

            with self.conn.cursor() as cur:
                cur.execute(
                    "SELECT tmdb_id FROM catalog_items WHERE tmdb_id = ANY(%s) ORDER BY tmdb_id",
                    (ids,),
                )
                self.assertEqual([r["tmdb_id"] for r in cur.fetchall()], ids)
        finally:
            for tmdb_id in ids:
                self._delete_item(tmdb_id)


if __name__ == "__main__":
    unittest.main()
