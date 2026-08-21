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
                content_type VARCHAR(10) NOT NULL,
                action VARCHAR(50) NOT NULL,
                rating_value DOUBLE PRECISION,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            CREATE INDEX IF NOT EXISTS idx_interactions_user ON interactions(user_id);
            CREATE INDEX IF NOT EXISTS idx_interactions_item ON interactions(tmdb_id, content_type);

            CREATE TABLE IF NOT EXISTS conversations (
                id SERIAL PRIMARY KEY,
                conversation_id TEXT NOT NULL,
                user_id TEXT NOT NULL,
                role VARCHAR(20) NOT NULL,
                content TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            CREATE INDEX IF NOT EXISTS idx_conversations_conversation_id ON conversations(conversation_id);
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

    def get_items_missing_embeddings(self, version: int, limit: int = 100) -> list[NormalizedCatalogItem]:
        """Fetch items that either have no embedding or an outdated embedding version."""
        cursor = self._connection.execute(
            """
            SELECT 
                tmdb_id, content_type, title, original_title, overview,
                original_language, release_date, vote_average, vote_count,
                popularity, adult, poster_path, backdrop_path
            FROM catalog_items
            WHERE embedding_version IS NULL OR embedding_version < %s
            LIMIT %s
            """,
            (version, limit),
        )
        rows = cursor.fetchall()
        
        items = []
        for row in rows:
            # We fetch minimal related data needed for embedding text document
            item_id = row["tmdb_id"]
            ctype = row["content_type"]
            
            # Fetch genres
            genre_rows = self._connection.execute(
                "SELECT genre_id FROM catalog_item_genres WHERE catalog_tmdb_id = %s AND content_type = %s",
                (item_id, ctype)
            ).fetchall()
            genre_ids = [r["genre_id"] for r in genre_rows]
            
            # Fetch people
            people_rows = self._connection.execute(
                """
                SELECT person_tmdb_id, person_name, role_type, character_name, credit_order
                FROM catalog_item_people
                WHERE catalog_tmdb_id = %s AND content_type = %s
                """,
                (item_id, ctype)
            ).fetchall()
            from app.pipelines.ingest_catalog import NormalizedPerson, NormalizedKeyword
            people = [
                NormalizedPerson(
                    person_tmdb_id=r["person_tmdb_id"],
                    person_name=r["person_name"],
                    role_type=r["role_type"],
                    character_name=r["character_name"] if r["character_name"] else None,
                    credit_order=r["credit_order"]
                ) for r in people_rows
            ]
            
            # Fetch keywords
            kw_rows = self._connection.execute(
                """
                SELECT keyword_tmdb_id, keyword_name
                FROM catalog_item_keywords
                WHERE catalog_tmdb_id = %s AND content_type = %s
                """,
                (item_id, ctype)
            ).fetchall()
            keywords = [
                NormalizedKeyword(
                    keyword_tmdb_id=r["keyword_tmdb_id"],
                    keyword_name=r["keyword_name"]
                ) for r in kw_rows
            ]

            item = NormalizedCatalogItem(
                tmdb_id=row["tmdb_id"],
                content_type=row["content_type"],
                title=row["title"],
                original_title=row["original_title"],
                overview=row["overview"],
                original_language=row["original_language"],
                release_date=row["release_date"],
                vote_average=row["vote_average"],
                vote_count=row["vote_count"],
                popularity=row["popularity"],
                adult=bool(row["adult"]),
                poster_path=row["poster_path"],
                backdrop_path=row["backdrop_path"],
                genre_ids=genre_ids,
                people=people,
                keywords=keywords,
            )
            items.append(item)
            
        return items

    def update_item_embeddings(self, tmdb_id: int, content_type: str, text_document: str, text_embedding: list[float], version: int) -> None:
        """Update an item with its newly generated text document and embedding."""
        self._connection.execute(
            """
            UPDATE catalog_items
            SET text_document = %s,
                text_embedding = %s::vector,
                embedding_version = %s
            WHERE tmdb_id = %s AND content_type = %s
            """,
            (text_document, text_embedding, version, tmdb_id, content_type)
        )
        self._connection.commit()

    def get_items_missing_poster_embeddings(self, limit: int = 50) -> list[dict]:
        """Fetch items that have a poster path but no poster embedding."""
        cursor = self._connection.execute(
            """
            SELECT tmdb_id, content_type, poster_path
            FROM catalog_items
            WHERE poster_path IS NOT NULL 
              AND poster_embedding IS NULL
            LIMIT %s
            """,
            (limit,)
        )
        return cursor.fetchall()

    def update_item_poster_embedding(self, tmdb_id: int, content_type: str, poster_embedding: list[float]) -> None:
        """Update an item with its newly generated poster embedding."""
        self._connection.execute(
            """
            UPDATE catalog_items
            SET poster_embedding = %s::vector
            WHERE tmdb_id = %s AND content_type = %s
            """,
            (poster_embedding, tmdb_id, content_type)
        )
        self._connection.commit()

    def recommend_by_description(self, tmdb_id: int, content_type: str, limit: int = 5) -> list[dict]:
        """Recommend similar items based on vector similarity of their text embeddings."""
        cursor = self._connection.execute(
            """
            SELECT text_embedding
            FROM catalog_items
            WHERE tmdb_id = %s AND content_type = %s
            """,
            (tmdb_id, content_type),
        )
        seed = cursor.fetchone()
        if not seed or not seed["text_embedding"]:
            return []

        cursor = self._connection.execute(
            """
            SELECT 
                tmdb_id, title, 
                1 - (text_embedding <=> %s::vector) AS score
            FROM catalog_items
            WHERE text_embedding IS NOT NULL
              AND NOT (tmdb_id = %s AND content_type = %s)
            ORDER BY text_embedding <=> %s::vector
            LIMIT %s
            """,
            (seed["text_embedding"], tmdb_id, content_type, seed["text_embedding"], limit),
        )
        return [
            {
                "tmdb_id": row["tmdb_id"],
                "title": row["title"],
                "score": round(row["score"], 4),
                "reason": f"Similarity: {round(row['score'] * 100)}%"
            }
            for row in cursor.fetchall()
        ]

    def recommend_by_cast(self, tmdb_id: int, content_type: str, limit: int = 5) -> list[dict]:
        """Recommend similar items based on shared cast and crew (director)."""
        cursor = self._connection.execute(
            """
            WITH seed_people AS (
                SELECT person_tmdb_id, role_type, person_name
                FROM catalog_item_people
                WHERE catalog_tmdb_id = %s AND content_type = %s
            ),
            seed_total AS (
                SELECT SUM(CASE WHEN role_type = 'crew' THEN 3 ELSE 1 END) AS max_score
                FROM seed_people
            )
            SELECT 
                c.tmdb_id, 
                c.title,
                (SUM(CASE WHEN p.role_type = 'crew' THEN 3 ELSE 1 END)::float / (SELECT max_score FROM seed_total)) AS score,
                string_agg(sp.person_name, ', ') AS shared_names
            FROM catalog_items c
            JOIN catalog_item_people p ON c.tmdb_id = p.catalog_tmdb_id AND c.content_type = p.content_type
            JOIN seed_people sp ON p.person_tmdb_id = sp.person_tmdb_id
            WHERE NOT (c.tmdb_id = %s AND c.content_type = %s)
            GROUP BY c.tmdb_id, c.title
            ORDER BY score DESC
            LIMIT %s
            """,
            (tmdb_id, content_type, tmdb_id, content_type, limit)
        )
        return [
            {
                "tmdb_id": row["tmdb_id"],
                "title": row["title"],
                "score": round(row["score"], 4),
                "reason": f"Shares: {row['shared_names']}"
            }
            for row in cursor.fetchall()
        ]

    def recommend_by_covers(self, seeds: list[tuple[int, str]], limit: int = 5) -> list[dict]:
        """Recommend similar items based on the average of 3 poster embeddings."""
        if not seeds or len(seeds) != 3:
            return []
            
        # First, we calculate the average embedding vector of the 3 requested seeds
        # We average across all matches (should be exactly 3 if they all exist)
        
        # Build flattened parameters for the 3 seeds
        query_params = []
        for tmdb_id, content_type in seeds:
            query_params.extend([tmdb_id, content_type])
            
        cursor = self._connection.execute(
            """
            SELECT AVG(poster_embedding) AS avg_embedding
            FROM catalog_items
            WHERE (
                (tmdb_id = %s AND content_type = %s) OR
                (tmdb_id = %s AND content_type = %s) OR
                (tmdb_id = %s AND content_type = %s)
            ) AND poster_embedding IS NOT NULL
            """,
            tuple(query_params)
        )
        row = cursor.fetchone()
        if not row or not row["avg_embedding"]:
            return []
            
        avg_embedding_str = row["avg_embedding"]

        # Now, find nearest neighbors to this average embedding
        # Append parameters for the exclusion clause
        search_params = [avg_embedding_str] + query_params + [avg_embedding_str, limit]
        cursor = self._connection.execute(
            """
            SELECT 
                tmdb_id, title, 
                1 - (poster_embedding <=> %s::vector) AS score
            FROM catalog_items
            WHERE poster_embedding IS NOT NULL
              AND NOT (
                (tmdb_id = %s AND content_type = %s) OR
                (tmdb_id = %s AND content_type = %s) OR
                (tmdb_id = %s AND content_type = %s)
              )
            ORDER BY poster_embedding <=> %s::vector
            LIMIT %s
            """,
            tuple(search_params),
        )
        
        return [
            {
                "tmdb_id": row["tmdb_id"],
                "title": row["title"],
                "score": round(row["score"], 4),
                "reason": "similar cover art style"
            }
            for row in cursor.fetchall()
        ]

    def search_by_text(self, query_embedding: list[float], limit: int = 5) -> list[dict]:
        """Search for items based on raw text embedding (e.g. from a user query)."""
        cursor = self._connection.execute(
            """
            SELECT 
                tmdb_id, title, text_document,
                1 - (text_embedding <=> %s::vector) AS score
            FROM catalog_items
            WHERE text_embedding IS NOT NULL
            ORDER BY text_embedding <=> %s::vector
            LIMIT %s
            """,
            (query_embedding, query_embedding, limit),
        )
        
        return [
            {
                "tmdb_id": row["tmdb_id"],
                "title": row["title"],
                "text_document": row["text_document"],
                "score": round(row["score"], 4)
            }
            for row in cursor.fetchall()
        ]
