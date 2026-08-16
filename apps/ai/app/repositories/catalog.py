from __future__ import annotations

import psycopg

from app.pipelines.ingest_catalog import NormalizedCatalogItem


class CatalogRepository:
    def __init__(self, connection: psycopg.Connection) -> None:
        self._connection = connection

    def init_schema(self) -> None:
        self._connection.execute(
            """
            CREATE EXTENSION IF NOT EXISTS vector;

            CREATE TABLE IF NOT EXISTS catalog_items (
                tmdb_id BIGINT NOT NULL,
                content_type VARCHAR(10) NOT NULL,
                title TEXT NOT NULL,
                original_title TEXT NOT NULL,
                overview TEXT NOT NULL,
                original_language VARCHAR(10),
                release_date TEXT,
                vote_average DOUBLE PRECISION,
                vote_count INTEGER,
                popularity DOUBLE PRECISION,
                adult INTEGER NOT NULL,
                poster_path TEXT,
                backdrop_path TEXT,
                text_document TEXT,
                text_embedding vector(384),
                poster_embedding vector(512),
                embedding_version INTEGER,
                PRIMARY KEY (tmdb_id, content_type)
            );

            CREATE TABLE IF NOT EXISTS catalog_item_genres (
                catalog_tmdb_id BIGINT NOT NULL,
                content_type VARCHAR(10) NOT NULL,
                genre_id INTEGER NOT NULL,
                PRIMARY KEY (catalog_tmdb_id, content_type, genre_id),
                FOREIGN KEY (catalog_tmdb_id, content_type)
                    REFERENCES catalog_items (tmdb_id, content_type)
                    ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS catalog_item_people (
                catalog_tmdb_id BIGINT NOT NULL,
                content_type VARCHAR(10) NOT NULL,
                person_tmdb_id BIGINT NOT NULL,
                person_name TEXT NOT NULL,
                role_type VARCHAR(50) NOT NULL,
                character_name TEXT NOT NULL DEFAULT '',
                credit_order INTEGER,
                PRIMARY KEY (catalog_tmdb_id, content_type, person_tmdb_id, role_type, character_name),
                FOREIGN KEY (catalog_tmdb_id, content_type)
                    REFERENCES catalog_items (tmdb_id, content_type)
                    ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS catalog_item_keywords (
                catalog_tmdb_id BIGINT NOT NULL,
                content_type VARCHAR(10) NOT NULL,
                keyword_tmdb_id BIGINT NOT NULL,
                keyword_name TEXT NOT NULL,
                PRIMARY KEY (catalog_tmdb_id, content_type, keyword_tmdb_id),
                FOREIGN KEY (catalog_tmdb_id, content_type)
                    REFERENCES catalog_items (tmdb_id, content_type)
                    ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS interactions (
                id SERIAL PRIMARY KEY,
                user_id TEXT NOT NULL,
                tmdb_id BIGINT NOT NULL,
                media_type VARCHAR(10) NOT NULL,
                action VARCHAR(50) NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            """
        )
        self._connection.commit()

    def upsert_items(self, items: list[NormalizedCatalogItem]) -> int:
        for item in items:
            self._upsert_item(item)
        self._connection.commit()
        return len(items)

    def count_items(self) -> int:
        row = self._connection.execute("SELECT COUNT(*) AS count FROM catalog_items").fetchone()
        return int(row["count"])

    def _upsert_item(self, item: NormalizedCatalogItem) -> None:
        self._connection.execute(
            """
            INSERT INTO catalog_items (
                tmdb_id,
                content_type,
                title,
                original_title,
                overview,
                original_language,
                release_date,
                vote_average,
                vote_count,
                popularity,
                adult,
                poster_path,
                backdrop_path
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT(tmdb_id, content_type) DO UPDATE SET
                title = excluded.title,
                original_title = excluded.original_title,
                overview = excluded.overview,
                original_language = excluded.original_language,
                release_date = excluded.release_date,
                vote_average = excluded.vote_average,
                vote_count = excluded.vote_count,
                popularity = excluded.popularity,
                adult = excluded.adult,
                poster_path = excluded.poster_path,
                backdrop_path = excluded.backdrop_path
            """,
            (
                item.tmdb_id,
                item.content_type,
                item.title,
                item.original_title,
                item.overview,
                item.original_language,
                item.release_date,
                item.vote_average,
                item.vote_count,
                item.popularity,
                int(item.adult),
                item.poster_path,
                item.backdrop_path,
            ),
        )

        self._connection.execute(
            "DELETE FROM catalog_item_genres WHERE catalog_tmdb_id = %s AND content_type = %s",
            (item.tmdb_id, item.content_type),
        )
        self._connection.execute(
            "DELETE FROM catalog_item_people WHERE catalog_tmdb_id = %s AND content_type = %s",
            (item.tmdb_id, item.content_type),
        )
        self._connection.execute(
            "DELETE FROM catalog_item_keywords WHERE catalog_tmdb_id = %s AND content_type = %s",
            (item.tmdb_id, item.content_type),
        )

        self._connection.cursor().executemany(
            """
            INSERT INTO catalog_item_genres (catalog_tmdb_id, content_type, genre_id)
            VALUES (%s, %s, %s)
            """,
            [(item.tmdb_id, item.content_type, genre_id) for genre_id in item.genre_ids],
        )
        self._connection.cursor().executemany(
            """
            INSERT INTO catalog_item_people (
                catalog_tmdb_id,
                content_type,
                person_tmdb_id,
                person_name,
                role_type,
                character_name,
                credit_order
            ) VALUES (%s, %s, %s, %s, %s, %s, %s)
            """,
            [
                (
                    item.tmdb_id,
                    item.content_type,
                    person.person_tmdb_id,
                    person.person_name,
                    person.role_type,
                    person.character_name or "",
                    person.credit_order,
                )
                for person in item.people
            ],
        )
        self._connection.cursor().executemany(
            """
            INSERT INTO catalog_item_keywords (
                catalog_tmdb_id,
                content_type,
                keyword_tmdb_id,
                keyword_name
            ) VALUES (%s, %s, %s, %s)
            """,
            [
                (
                    item.tmdb_id,
                    item.content_type,
                    keyword.keyword_tmdb_id,
                    keyword.keyword_name,
                )
                for keyword in item.keywords
            ],
        )
