from __future__ import annotations

from collections import defaultdict
from typing import Any

import psycopg

from app.pipelines.ingest_catalog import (
    NormalizedCatalogItem,
    NormalizedKeyword,
    NormalizedPerson,
)
from app.services.embedder import GENRE_MAP


def build_profile_seed_map(
    user_interacted_items: list[dict],
) -> dict[tuple[int, str], dict[str, Any]]:
    """
    Collapse a user's interactions into one seed entry per title.

    The strongest signal wins: the highest weight, and among events of equal
    weight the most recent one (callers pass interactions ordered newest first).
    Each entry keeps the action, rating and timestamp of the event that won, so
    the recommendation reason can describe what the user actually did.
    """
    seed_map: dict[tuple[int, str], dict[str, Any]] = {}
    for item in user_interacted_items:
        key = (item["tmdb_id"], item["content_type"])
        weight = max(0.1, float(item.get("weight", 1.0)))
        existing = seed_map.get(key)
        if existing is None or weight > existing["weight"]:
            seed_map[key] = {
                "weight": weight,
                "action": item.get("action"),
                "rating_value": item.get("rating_value"),
                "created_at": item.get("created_at"),
            }
    return seed_map


def seed_rank(
    row: dict,
    seed_map: dict[tuple[int, str], dict[str, Any]],
) -> tuple:
    """
    Ranking key for profile seeds: highest weight first, then the most recent
    interaction, then the lowest id. Ordering is fully determined by the data,
    so the chosen seed no longer depends on the order the database returns rows.
    """
    key = (row["tmdb_id"], row["content_type"])
    seed = seed_map.get(key)
    if seed is None:
        return (1.0, float("-inf"), -int(row["tmdb_id"]), str(row["content_type"]))
    created_at = seed.get("created_at")
    return (
        float(seed["weight"]),
        created_at.timestamp() if created_at is not None else float("-inf"),
        -int(row["tmdb_id"]),
        str(row["content_type"]),
    )


def describe_profile_seed(seed: dict[str, Any] | None, title: str) -> str:
    """
    Describe why a title was recommended from the interaction that won the seed
    ranking: a rating reports its value, a watchlist entry its list, a view its
    playback. Anything else falls back to a like.
    """
    action = (seed or {}).get("action")
    if action == "rate":
        rating = (seed or {}).get("rating_value")
        if rating is None:
            return f"Because you rated {title}"
        return f"Because you rated {title} {float(rating):g}"
    if action == "watchlist":
        return f"Because {title} is on your watchlist"
    if action == "view":
        return f"Because you watched {title}"
    return f"Because you liked {title}"


def parse_embedding(value: Any) -> Any:
    """Return a pgvector column value as a float32 numpy array."""
    import json

    import numpy as np

    if isinstance(value, str):
        return np.array(
            json.loads(value)
            if value.startswith("[")
            else [float(x) for x in value.strip("[]").split(",")],
            dtype=np.float32,
        )
    return np.array(value, dtype=np.float32)


def closest_seed_reasons(
    result_vectors: list[Any],
    seed_entries: list[tuple[str, str, Any]],
) -> list[str]:
    """
    Return the reason of the seed each recommendation is closest to, so every
    result explains itself instead of repeating one profile-wide reason.

    Seeds are expected in a deterministic order (see seed_rank) because the
    closest seed is resolved by the first maximum when distances tie.
    """
    import numpy as np

    if not result_vectors:
        return []

    seed_matrix = np.array([vec for _, _, vec in seed_entries], dtype=np.float32)
    seed_reasons = [reason for _, reason, _ in seed_entries]
    result_matrix = np.array(result_vectors, dtype=np.float32)
    closest = np.argmax(result_matrix @ seed_matrix.T, axis=1)
    return [seed_reasons[int(index)] for index in closest]


class CatalogRepository:
    SIMILARITY_CUTOFF: float = 0.45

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
                poster_embedding_version INTEGER,
                poster_embedding_error TEXT,
                poster_embedding_attempted_at TIMESTAMP,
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
                content_type VARCHAR(10) NOT NULL DEFAULT 'movie',
                action VARCHAR(50) NOT NULL,
                rating_value DOUBLE PRECISION,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            ALTER TABLE interactions DROP COLUMN IF EXISTS media_type;
            ALTER TABLE interactions ADD COLUMN IF NOT EXISTS content_type VARCHAR(10) NOT NULL DEFAULT 'movie';
            ALTER TABLE interactions ADD COLUMN IF NOT EXISTS rating_value DOUBLE PRECISION;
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
            CREATE INDEX IF NOT EXISTS idx_conversations_owner
                ON conversations(conversation_id, user_id);

            ALTER TABLE catalog_items ADD COLUMN IF NOT EXISTS poster_embedding_version INTEGER;
            ALTER TABLE catalog_items ADD COLUMN IF NOT EXISTS poster_embedding_error TEXT;
            ALTER TABLE catalog_items ADD COLUMN IF NOT EXISTS poster_embedding_attempted_at TIMESTAMP;

            UPDATE catalog_items
            SET poster_embedding = NULL,
                poster_embedding_version = NULL
            WHERE poster_embedding IS NOT NULL
              AND poster_embedding_version IS NULL
              AND tmdb_id IN (
                  SELECT tmdb_id
                  FROM catalog_items
                  GROUP BY tmdb_id
                  HAVING COUNT(DISTINCT content_type) > 1
              );

            UPDATE catalog_items
            SET poster_embedding_version = 1
            WHERE poster_embedding IS NOT NULL
              AND poster_embedding_version IS NULL;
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
            ON CONFLICT DO NOTHING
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
            ON CONFLICT DO NOTHING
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
            ON CONFLICT DO NOTHING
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
        if not rows:
            return []

        item_keys = [(r["tmdb_id"], r["content_type"]) for r in rows]
        genres_by_key: dict[tuple[int, str], list[int]] = defaultdict(list)
        people_by_key: dict[tuple[int, str], list[NormalizedPerson]] = defaultdict(list)
        keywords_by_key: dict[tuple[int, str], list[NormalizedKeyword]] = defaultdict(list)

        placeholders = ", ".join(["(%s, %s)"] * len(item_keys))
        flat_params = [val for k in item_keys for val in k]

        with self._connection.cursor() as cur:
            cur.execute(
                f"""
                SELECT catalog_tmdb_id, content_type, genre_id
                FROM catalog_item_genres
                WHERE (catalog_tmdb_id, content_type) IN ({placeholders})
                """,
                flat_params,
            )
            for r in cur.fetchall():
                genres_by_key[(r["catalog_tmdb_id"], r["content_type"])].append(r["genre_id"])

            cur.execute(
                f"""
                SELECT catalog_tmdb_id, content_type, person_tmdb_id, person_name, role_type, character_name, credit_order
                FROM catalog_item_people
                WHERE (catalog_tmdb_id, content_type) IN ({placeholders})
                """,
                flat_params,
            )
            for r in cur.fetchall():
                people_by_key[(r["catalog_tmdb_id"], r["content_type"])].append(
                    NormalizedPerson(
                        person_tmdb_id=r["person_tmdb_id"],
                        person_name=r["person_name"],
                        role_type=r["role_type"],
                        character_name=r["character_name"] if r["character_name"] else None,
                        credit_order=r["credit_order"],
                    )
                )

            cur.execute(
                f"""
                SELECT catalog_tmdb_id, content_type, keyword_tmdb_id, keyword_name
                FROM catalog_item_keywords
                WHERE (catalog_tmdb_id, content_type) IN ({placeholders})
                """,
                flat_params,
            )
            for r in cur.fetchall():
                keywords_by_key[(r["catalog_tmdb_id"], r["content_type"])].append(
                    NormalizedKeyword(
                        keyword_tmdb_id=r["keyword_tmdb_id"],
                        keyword_name=r["keyword_name"],
                    )
                )

        items = []
        for row in rows:
            key = (row["tmdb_id"], row["content_type"])
            items.append(
                NormalizedCatalogItem(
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
                    genre_ids=genres_by_key.get(key, []),
                    people=people_by_key.get(key, []),
                    keywords=keywords_by_key.get(key, []),
                )
            )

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

    def update_items_embeddings_batch(
        self,
        updates: list[tuple[str, list[float], int, int, str]],
    ) -> None:
        """Batch update items with their newly generated text documents and embeddings."""
        if not updates:
            return
        sql = """
            UPDATE catalog_items
            SET text_document = %s,
                text_embedding = %s::vector,
                embedding_version = %s
            WHERE tmdb_id = %s AND content_type = %s
        """
        with self._connection.cursor() as cur:
            cur.executemany(sql, updates)
        self._connection.commit()

    def get_items_missing_poster_embeddings(
        self, version: int = 1, limit: int = 50, retry_failed: bool = False
    ) -> list[dict]:
        """Fetch poster embeddings that are missing, stale, or ready to retry."""
        retry_clause = (
            ""
            if retry_failed
            else "AND (poster_embedding_attempted_at IS NULL OR poster_embedding_attempted_at < CURRENT_TIMESTAMP - INTERVAL '24 hours')"
        )
        cursor = self._connection.execute(
            f"""
            SELECT tmdb_id, content_type, poster_path
            FROM catalog_items
            WHERE poster_path IS NOT NULL
              AND (
                  poster_embedding IS NULL
                  OR poster_embedding_version IS NULL
                  OR poster_embedding_version < %s
              )
              {retry_clause}
            LIMIT %s
            """,
            (version, limit),
        )
        return cursor.fetchall()

    def update_item_poster_embedding(
        self,
        tmdb_id: int,
        content_type: str,
        poster_embedding: list[float],
        version: int = 1,
    ) -> None:
        """Update an item with its newly generated poster embedding."""
        self._connection.execute(
            """
            UPDATE catalog_items
            SET poster_embedding = %s::vector,
                poster_embedding_version = %s,
                poster_embedding_error = NULL,
                poster_embedding_attempted_at = CURRENT_TIMESTAMP
            WHERE tmdb_id = %s AND content_type = %s
            """,
            (poster_embedding, version, tmdb_id, content_type),
        )
        self._connection.commit()

    def update_poster_embedding(
        self,
        tmdb_id: int,
        content_type: str,
        poster_embedding: list[float],
        version: int = 1,
    ) -> None:
        """Helper to update an item's poster embedding for deferred visual ingestion."""
        self.update_item_poster_embedding(
            tmdb_id=tmdb_id,
            content_type=content_type,
            poster_embedding=poster_embedding,
            version=version,
        )

    def mark_poster_embedding_failed(
        self, tmdb_id: int, content_type: str, error: str
    ) -> None:
        """Record a retryable poster failure without inserting a fake vector."""
        self._connection.execute(
            """
            UPDATE catalog_items
            SET poster_embedding_error = %s,
                poster_embedding_attempted_at = CURRENT_TIMESTAMP
            WHERE tmdb_id = %s AND content_type = %s
            """,
            (error[:1000], tmdb_id, content_type),
        )
        self._connection.commit()

    def update_items_poster_embeddings_batch(
        self,
        updates: list[tuple[list[float], int, int, str]],
    ) -> None:
        """Batch update items with their newly generated poster embeddings."""
        if not updates:
            return
        sql = """
            UPDATE catalog_items
            SET poster_embedding = %s::vector,
                poster_embedding_version = %s,
                poster_embedding_error = NULL,
                poster_embedding_attempted_at = CURRENT_TIMESTAMP
            WHERE tmdb_id = %s AND content_type = %s
        """
        with self._connection.cursor() as cur:
            cur.executemany(sql, updates)
        self._connection.commit()

    def mark_poster_embeddings_failed_batch(
        self,
        failures: list[tuple[str, int, str]],
    ) -> None:
        """Batch record retryable poster failures."""
        if not failures:
            return
        sql = """
            UPDATE catalog_items
            SET poster_embedding_error = %s,
                poster_embedding_attempted_at = CURRENT_TIMESTAMP
            WHERE tmdb_id = %s AND content_type = %s
        """
        with self._connection.cursor() as cur:
            cur.executemany(sql, [(err[:1000], tid, ctype) for err, tid, ctype in failures])
        self._connection.commit()

    def recommend_by_description(
        self,
        tmdb_id: int,
        content_type: str,
        limit: int = 5,
        offset: int = 0,
        fallback_title: str | None = None,
        fallback_overview: str | None = None,
        fallback_genre_ids: list[int] | None = None,
        fallback_poster_path: str | None = None,
        fallback_release_date: str | None = None,
        embedder: Any | None = None,
    ) -> list[dict]:
        """Recommend similar items based on plot/theme text embedding with JIT fallback and 0.45 cutoff."""
        cursor = self._connection.execute(
            """
            SELECT text_embedding, title
            FROM catalog_items
            WHERE tmdb_id = %s AND content_type = %s
            """,
            (tmdb_id, content_type),
        )
        seed = cursor.fetchone()
        seed_vector = seed["text_embedding"] if seed else None

        # Overview-first query formulation & JIT on-demand text embedding:
        # When an overview is provided with sufficient length (>= 20 chars), formulate the query
        # vector from Genres and Overview (omitting Title prefix) to eliminate lexical title bias.
        has_sufficient_overview = bool(fallback_overview and len(fallback_overview.strip()) >= 20)

        query_vector = None
        if has_sufficient_overview and embedder is not None:
            doc_parts = []
            if fallback_genre_ids:
                gnames = [GENRE_MAP.get(gid) for gid in fallback_genre_ids if gid in GENRE_MAP]
                if gnames:
                    doc_parts.append(f"Genres: {', '.join(gnames)}")
            doc_parts.append(f"Overview: {fallback_overview.strip()}")
            query_doc = "\n".join(doc_parts)

            generated = embedder.generate_text_embeddings([query_doc])
            if generated:
                query_vector = generated[0]

            # JIT on-demand persistence for un-ingested titles
            if not seed and query_vector:
                try:
                    self.ingest_jit_item(
                        tmdb_id=tmdb_id,
                        content_type=content_type,
                        title=fallback_title or f"TMDB {tmdb_id}",
                        overview=fallback_overview,
                        genre_ids=fallback_genre_ids,
                        text_embedding=query_vector,
                        poster_path=fallback_poster_path,
                        release_date=fallback_release_date,
                    )
                except Exception:
                    pass
        elif seed_vector:
            query_vector = seed_vector

        # If still no vector (e.g. unknown title with no overview provided), fall back to genre or general popular
        if not query_vector:
            if fallback_genre_ids:
                return self.get_genre_popular_items(
                    genre_ids=fallback_genre_ids,
                    limit=limit,
                    offset=offset,
                    exclude_keys={(tmdb_id, content_type)},
                )
            return self.get_popular_items(
                limit=limit,
                offset=offset,
                exclude_keys={(tmdb_id, content_type)},
            )

        # Vector search in pgvector (excluding items with missing or empty overviews)
        cursor = self._connection.execute(
            """
            SELECT 
                tmdb_id, content_type, title, poster_path,
                1 - (text_embedding <=> %s::vector) AS score
            FROM catalog_items
            WHERE text_embedding IS NOT NULL
              AND overview IS NOT NULL AND length(trim(overview)) >= 20
              AND NOT (tmdb_id = %s AND content_type = %s)
            ORDER BY text_embedding <=> %s::vector
            LIMIT %s OFFSET %s
            """,
            (query_vector, tmdb_id, content_type, query_vector, limit, offset),
        )

        # Apply empirical 0.45 cutoff and guarantee descending score order
        valid_results = [
            {
                "tmdb_id": row["tmdb_id"],
                "content_type": row["content_type"],
                "title": row["title"],
                "poster_path": row.get("poster_path"),
                "score": round(row["score"], 4),
                "reason": f"Similarity: {round(row['score'] * 100)}%",
                "match_type": "similarity",
            }
            for row in cursor.fetchall()
            if row["score"] >= self.SIMILARITY_CUTOFF
        ]
        valid_results.sort(key=lambda r: r["score"], reverse=True)

        # Backfill if below limit
        if len(valid_results) < limit:
            needed = limit - len(valid_results)
            exclude_keys = {(tmdb_id, content_type)} | {
                (r["tmdb_id"], r["content_type"]) for r in valid_results
            }
            genre_ids = fallback_genre_ids
            if not genre_ids and seed:
                g_cur = self._connection.execute(
                    "SELECT genre_id FROM catalog_item_genres WHERE catalog_tmdb_id = %s AND content_type = %s",
                    (tmdb_id, content_type),
                )
                genre_ids = [r["genre_id"] for r in g_cur.fetchall()]

            backfills = self.get_genre_popular_items(
                genre_ids=genre_ids or [],
                limit=needed,
                offset=0,
                exclude_keys=exclude_keys,
            )
            valid_results.extend(backfills)

            if len(valid_results) < limit:
                needed = limit - len(valid_results)
                exclude_keys = exclude_keys | {
                    (r["tmdb_id"], r["content_type"]) for r in backfills
                }
                general_backfills = self.get_popular_items(
                    limit=needed,
                    offset=0,
                    exclude_keys=exclude_keys,
                )
                valid_results.extend(general_backfills)

        return valid_results

    def recommend_by_cast(
        self,
        tmdb_id: int,
        content_type: str,
        limit: int = 5,
        offset: int = 0,
        fallback_genre_ids: list[int] | None = None,
    ) -> list[dict]:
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
                c.content_type, 
                c.title,
                c.poster_path,
                (SUM(CASE WHEN p.role_type = 'crew' THEN 3 ELSE 1 END)::float / (SELECT max_score FROM seed_total)) AS score,
                string_agg(DISTINCT sp.person_name, ', ') AS shared_names
            FROM catalog_items c
            JOIN catalog_item_people p ON c.tmdb_id = p.catalog_tmdb_id AND c.content_type = p.content_type
            JOIN seed_people sp ON p.person_tmdb_id = sp.person_tmdb_id
            WHERE NOT (c.tmdb_id = %s AND c.content_type = %s)
            GROUP BY c.tmdb_id, c.content_type, c.title, c.poster_path
            ORDER BY score DESC
            LIMIT %s OFFSET %s
            """,
            (tmdb_id, content_type, tmdb_id, content_type, limit, offset),
        )

        results = []
        for row in cursor.fetchall():
            raw_names = row["shared_names"] or ""
            deduped_names = list(dict.fromkeys([n.strip() for n in raw_names.split(",") if n.strip()]))[:3]
            display_names = ", ".join(deduped_names)
            results.append({
                "tmdb_id": row["tmdb_id"],
                "content_type": row["content_type"],
                "title": row["title"],
                "poster_path": row.get("poster_path"),
                "score": round(row["score"], 4),
                "reason": f"Shares: {display_names}",
                "match_type": "cast",
            })

        # Graceful backfill if title has no recorded cast/crew in DB
        if not results:
            genre_ids = fallback_genre_ids
            if not genre_ids:
                g_cur = self._connection.execute(
                    "SELECT genre_id FROM catalog_item_genres WHERE catalog_tmdb_id = %s AND content_type = %s",
                    (tmdb_id, content_type),
                )
                genre_ids = [r["genre_id"] for r in g_cur.fetchall()]
            results = self.get_genre_popular_items(
                genre_ids=genre_ids or [],
                limit=limit,
                offset=offset,
                exclude_keys={(tmdb_id, content_type)},
            )
            if len(results) < limit:
                needed = limit - len(results)
                exclude_keys = {(tmdb_id, content_type)} | {
                    (r["tmdb_id"], r["content_type"]) for r in results
                }
                general = self.get_popular_items(
                    limit=needed,
                    offset=0,
                    exclude_keys=exclude_keys,
                )
                results.extend(general)
        return results

    def recommend_by_covers(self, seeds: list[tuple[int, str]], limit: int = 5, offset: int = 0) -> list[dict]:
        """Recommend similar items based on the average of poster embeddings across seeds."""
        if not seeds:
            return []

        # Build composite parameters and clauses dynamically
        query_params: list[object] = []
        seed_clauses = []
        seed_ids: list[int] = []
        for tmdb_id, content_type in seeds:
            seed_clauses.append("(tmdb_id = %s AND content_type = %s)")
            query_params.extend([tmdb_id, content_type])
            seed_ids.append(tmdb_id)

        seed_or_sql = " OR ".join(seed_clauses)
        cursor = self._connection.execute(
            f"""
            SELECT poster_embedding
            FROM catalog_items
            WHERE ({seed_or_sql}) AND poster_embedding IS NOT NULL
            """,
            tuple(query_params)
        )
        rows = cursor.fetchall()
        if not rows:
            # None of the seeds have poster embeddings; backfill with popular items
            return self.get_popular_items(limit=limit, offset=offset, exclude_keys=set(seeds))

        import numpy as np
        vectors = []
        for r in rows:
            raw = r["poster_embedding"]
            if hasattr(raw, "tolist"):
                vec = np.array(raw.tolist(), dtype=np.float32)
            elif isinstance(raw, (list, tuple)):
                vec = np.array(raw, dtype=np.float32)
            elif isinstance(raw, str):
                vec = np.fromstring(raw.strip("[]"), sep=",", dtype=np.float32)
            else:
                vec = np.array(raw, dtype=np.float32)
            vectors.append(vec)

        avg_vec = np.mean(vectors, axis=0)
        norm = np.linalg.norm(avg_vec)
        if norm > 0:
            avg_vec = avg_vec / norm
        avg_embedding_str = "[" + ",".join(str(float(x)) for x in avg_vec) + "]"

        # Find nearest neighbors to this average embedding
        # Exclude both exact composite keys and numeric seed IDs to prevent collisions
        seed_id_placeholders = ", ".join(["%s"] * len(seed_ids))
        search_params = [avg_embedding_str] + query_params + seed_ids + [avg_embedding_str, limit, offset]
        cursor = self._connection.execute(
            f"""
            SELECT 
                tmdb_id, content_type, title, poster_path,
                1 - (poster_embedding <=> %s::vector) AS score
            FROM catalog_items
            WHERE poster_embedding IS NOT NULL
              AND NOT ({seed_or_sql})
              AND tmdb_id NOT IN ({seed_id_placeholders})
            ORDER BY poster_embedding <=> %s::vector
            LIMIT %s OFFSET %s
            """,
            tuple(search_params),
        )

        results = [
            {
                "tmdb_id": row["tmdb_id"],
                "content_type": row["content_type"],
                "title": row["title"],
                "poster_path": row.get("poster_path"),
                "score": round(row["score"], 4),
                "reason": "similar cover art style",
                "match_type": "cover",
            }
            for row in cursor.fetchall()
        ]
        results.sort(key=lambda r: r["score"], reverse=True)
        return results



    def get_popular_items(
        self,
        limit: int = 10,
        offset: int = 0,
        exclude_keys: set[tuple[int, str]] | None = None,
    ) -> list[dict]:
        """Fetch popular items from catalog for cold-start fallback."""
        params: list[object] = []
        exclusion_sql = ""
        if exclude_keys:
            clauses = []
            for tmdb_id, content_type in exclude_keys:
                clauses.append("(tmdb_id = %s AND content_type = %s)")
                params.extend([tmdb_id, content_type])
            if clauses:
                exclusion_sql = "WHERE NOT (" + " OR ".join(clauses) + ")"

        params.extend([limit, offset])
        cursor = self._connection.execute(
            f"""
            SELECT tmdb_id, content_type, title, poster_path, popularity, vote_average
            FROM catalog_items
            {exclusion_sql}
            ORDER BY popularity DESC NULLS LAST, vote_average DESC NULLS LAST
            LIMIT %s OFFSET %s
            """,
            tuple(params),
        )
        return [
            {
                "tmdb_id": row["tmdb_id"],
                "content_type": row["content_type"],
                "title": row["title"],
                "poster_path": row.get("poster_path"),
                "score": round(min(0.20, max(0.01, (row["popularity"] or 10.0) / 1000.0)), 4),
                "reason": "Popular on CineBox",
                "match_type": "popularity",
            }
            for row in cursor.fetchall()
        ]

    def get_genre_popular_items(
        self,
        genre_ids: list[int],
        limit: int = 10,
        offset: int = 0,
        exclude_keys: set[tuple[int, str]] | None = None,
    ) -> list[dict]:
        """Fetch popular items matching one or more genre IDs for targeted backfill."""
        if not genre_ids:
            return self.get_popular_items(limit=limit, offset=offset, exclude_keys=exclude_keys)

        params: list[object] = []
        conditions: list[str] = []

        genre_placeholders = ", ".join(["%s"] * len(genre_ids))
        conditions.append(f"g.genre_id IN ({genre_placeholders})")
        params.extend(genre_ids)

        if exclude_keys:
            clauses = []
            for tmdb_id, content_type in exclude_keys:
                clauses.append("(c.tmdb_id = %s AND c.content_type = %s)")
                params.extend([tmdb_id, content_type])
            if clauses:
                conditions.append("NOT (" + " OR ".join(clauses) + ")")

        where_clause = "WHERE " + " AND ".join(conditions)
        params.extend([limit, offset])

        primary_genre_name = GENRE_MAP.get(genre_ids[0], "Genre")
        cursor = self._connection.execute(
            f"""
            SELECT DISTINCT c.tmdb_id, c.content_type, c.title, c.poster_path, c.popularity, c.vote_average
            FROM catalog_items c
            JOIN catalog_item_genres g ON g.catalog_tmdb_id = c.tmdb_id AND g.content_type = c.content_type
            {where_clause}
            ORDER BY c.popularity DESC NULLS LAST, c.vote_average DESC NULLS LAST
            LIMIT %s OFFSET %s
            """,
            tuple(params),
        )
        return [
            {
                "tmdb_id": row["tmdb_id"],
                "content_type": row["content_type"],
                "title": row["title"],
                "poster_path": row.get("poster_path"),
                "score": round(min(0.20, max(0.01, (row["popularity"] or 10.0) / 1000.0)), 4),
                "reason": f"Popular in {primary_genre_name}",
                "match_type": "popularity",
            }
            for row in cursor.fetchall()
        ]

    def ingest_jit_item(
        self,
        tmdb_id: int,
        content_type: str,
        title: str,
        overview: str,
        genre_ids: list[int] | None = None,
        text_embedding: list[float] | None = None,
        poster_path: str | None = None,
        release_date: str | None = None,
    ) -> None:
        """Dynamically store an external movie and its text embedding with concurrency protection."""
        parts = []
        if genre_ids:
            genre_names = [GENRE_MAP.get(gid) for gid in genre_ids if gid in GENRE_MAP]
            if genre_names:
                parts.append(f"Genres: {', '.join(genre_names)}")
        if overview:
            parts.append(f"Overview: {overview}")
        title_type = "Movie" if content_type == "movie" else "TV Show"
        parts.append(f"Title: {title} ({title_type})")
        if release_date:
            parts.append(f"Release Date: {release_date}")
        text_document = "\n".join(parts)

        self._connection.execute(
            """
            INSERT INTO catalog_items (
                tmdb_id, content_type, title, original_title, overview, text_document,
                text_embedding, embedding_version, poster_path, release_date, adult
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s::vector, 1, %s, %s, 0)
            ON CONFLICT (tmdb_id, content_type) DO NOTHING;
            """,
            (
                tmdb_id,
                content_type,
                title,
                title,
                overview,
                text_document,
                text_embedding,
                poster_path,
                release_date,
            ),
        )

        if genre_ids:
            for gid in genre_ids:
                self._connection.execute(
                    """
                    INSERT INTO catalog_item_genres (catalog_tmdb_id, content_type, genre_id)
                    VALUES (%s, %s, %s)
                    ON CONFLICT (catalog_tmdb_id, content_type, genre_id) DO NOTHING;
                    """,
                    (tmdb_id, content_type, gid),
                )
        self._connection.commit()

    def item_exists(self, tmdb_id: int, content_type: str) -> bool:
        """Checks whether the catalog item exists in the catalog_items table."""
        cursor = self._connection.execute(
            """
            SELECT 1
            FROM catalog_items
            WHERE tmdb_id = %s AND content_type = %s
            LIMIT 1;
            """,
            (tmdb_id, content_type),
        )
        return cursor.fetchone() is not None

    def has_people(self, tmdb_id: int, content_type: str) -> bool:
        """Checks whether the catalog item has any cast/crew associated with it in catalog_item_people."""
        cursor = self._connection.execute(
            """
            SELECT 1
            FROM catalog_item_people
            WHERE catalog_tmdb_id = %s AND content_type = %s
            LIMIT 1;
            """,
            (tmdb_id, content_type),
        )
        return cursor.fetchone() is not None

    def has_poster_embedding(self, tmdb_id: int, content_type: str) -> bool:
        """Checks whether the catalog item has a stored visual poster embedding."""
        cursor = self._connection.execute(
            """
            SELECT 1
            FROM catalog_items
            WHERE tmdb_id = %s AND content_type = %s AND poster_embedding IS NOT NULL
            LIMIT 1;
            """,
            (tmdb_id, content_type),
        )
        return cursor.fetchone() is not None

    def insert_jit_full_item(
        self,
        item: NormalizedCatalogItem,
        text_document: str | None = None,
        text_embedding: list[float] | None = None,
        poster_embedding: list[float] | None = None,
        embedding_version: int = 1,
        poster_embedding_version: int = 1,
    ) -> None:
        """
        Dynamically and idempotently insert or update a catalog item and its related
        genres, people, and keywords without destructive deletions or deadlocks.
        Uses COALESCE to merge missing attributes into existing rows.
        """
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
                backdrop_path,
                text_document,
                text_embedding,
                embedding_version,
                poster_embedding,
                poster_embedding_version
            ) VALUES (
                %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                %s::vector, %s, %s::vector, %s
            )
            ON CONFLICT (tmdb_id, content_type) DO UPDATE SET
                title = COALESCE(EXCLUDED.title, catalog_items.title),
                original_title = COALESCE(EXCLUDED.original_title, catalog_items.original_title),
                overview = COALESCE(EXCLUDED.overview, catalog_items.overview),
                original_language = COALESCE(EXCLUDED.original_language, catalog_items.original_language),
                release_date = COALESCE(EXCLUDED.release_date, catalog_items.release_date),
                vote_average = COALESCE(EXCLUDED.vote_average, catalog_items.vote_average),
                vote_count = COALESCE(EXCLUDED.vote_count, catalog_items.vote_count),
                popularity = COALESCE(EXCLUDED.popularity, catalog_items.popularity),
                poster_path = COALESCE(EXCLUDED.poster_path, catalog_items.poster_path),
                backdrop_path = COALESCE(EXCLUDED.backdrop_path, catalog_items.backdrop_path),
                text_document = COALESCE(EXCLUDED.text_document, catalog_items.text_document),
                text_embedding = COALESCE(EXCLUDED.text_embedding, catalog_items.text_embedding),
                embedding_version = COALESCE(EXCLUDED.embedding_version, catalog_items.embedding_version),
                poster_embedding = COALESCE(EXCLUDED.poster_embedding, catalog_items.poster_embedding),
                poster_embedding_version = COALESCE(EXCLUDED.poster_embedding_version, catalog_items.poster_embedding_version);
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
                text_document,
                text_embedding,
                embedding_version if text_embedding is not None else None,
                poster_embedding,
                poster_embedding_version if poster_embedding is not None else None,
            ),
        )

        if item.genre_ids:
            self._connection.cursor().executemany(
                """
                INSERT INTO catalog_item_genres (catalog_tmdb_id, content_type, genre_id)
                VALUES (%s, %s, %s)
                ON CONFLICT DO NOTHING;
                """,
                [(item.tmdb_id, item.content_type, gid) for gid in item.genre_ids],
            )

        if item.people:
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
                ON CONFLICT DO NOTHING;
                """,
                [
                    (
                        item.tmdb_id,
                        item.content_type,
                        p.person_tmdb_id,
                        p.person_name,
                        p.role_type,
                        p.character_name or "",
                        p.credit_order,
                    )
                    for p in item.people
                ],
            )

        if item.keywords:
            self._connection.cursor().executemany(
                """
                INSERT INTO catalog_item_keywords (
                    catalog_tmdb_id,
                    content_type,
                    keyword_tmdb_id,
                    keyword_name
                ) VALUES (%s, %s, %s, %s)
                ON CONFLICT DO NOTHING;
                """,
                [
                    (
                        item.tmdb_id,
                        item.content_type,
                        k.keyword_tmdb_id,
                        k.keyword_name,
                    )
                    for k in item.keywords
                ],
            )

        self._connection.commit()

    def recommend_by_profile_embedding(
        self,
        user_interacted_items: list[dict],
        exclude_keys: set[tuple[int, str]] | None = None,
        limit: int = 10,
        offset: int = 0,
    ) -> list[dict]:
        """
        Build a user profile preference embedding from interacted items weighted by action,
        and find nearest neighbor items in pgvector.
        """
        if not user_interacted_items:
            return self.get_popular_items(limit=limit, offset=offset, exclude_keys=exclude_keys)

        # Lookup embeddings and titles for user items
        clauses = []
        params: list[object] = []
        seed_map = build_profile_seed_map(user_interacted_items)
        for item in user_interacted_items:
            clauses.append("(tmdb_id = %s AND content_type = %s)")
            params.extend([item["tmdb_id"], item["content_type"]])

        cursor = self._connection.execute(
            f"""
            SELECT tmdb_id, content_type, title, text_embedding
            FROM catalog_items
            WHERE ({' OR '.join(clauses)}) AND text_embedding IS NOT NULL
            """,
            tuple(params),
        )
        rows = cursor.fetchall()
        if not rows:
            return self.get_popular_items(limit=limit, offset=offset, exclude_keys=exclude_keys)

        # Order the seeds deterministically, then build the weighted centroid and
        # keep each seed's own reason for the per-item explanation below.
        rows = sorted(rows, key=lambda r: seed_rank(r, seed_map), reverse=True)
        seed_entries: list[tuple[str, str, Any]] = []

        centroid = None
        total_weight = 0.0

        for r in rows:
            key = (r["tmdb_id"], r["content_type"])
            seed = seed_map.get(key)
            w = seed["weight"] if seed else 1.0
            vec = parse_embedding(r["text_embedding"])
            seed_entries.append((r["title"], describe_profile_seed(seed, r["title"]), vec))

            if centroid is None:
                centroid = w * vec
            else:
                centroid += w * vec
            total_weight += w

        if total_weight > 0 and centroid is not None:
            centroid = (centroid / total_weight).tolist()
        else:
            return self.get_popular_items(limit=limit, offset=offset, exclude_keys=exclude_keys)

        # Query nearest neighbors
        all_exclude = set(exclude_keys or set())
        for r in rows:
            all_exclude.add((r["tmdb_id"], r["content_type"]))

        search_params: list[object] = [centroid]
        exclusion_sql = ""
        if all_exclude:
            ex_clauses = []
            for tmdb_id, content_type in all_exclude:
                ex_clauses.append("(tmdb_id = %s AND content_type = %s)")
                search_params.extend([tmdb_id, content_type])
            exclusion_sql = "AND NOT (" + " OR ".join(ex_clauses) + ")"

        search_params.extend([centroid, limit, offset])

        query = f"""
            SELECT 
                tmdb_id, content_type, title, poster_path, text_embedding,
                1 - (text_embedding <=> %s::vector) AS score
            FROM catalog_items
            WHERE text_embedding IS NOT NULL
              {exclusion_sql}
            ORDER BY text_embedding <=> %s::vector
            LIMIT %s OFFSET %s
        """
        cursor = self._connection.execute(query, tuple(search_params))
        result_rows = cursor.fetchall()

        # Explain each recommendation with the seed it is closest to, instead of
        # repeating one profile-wide reason on every result.
        reasons = closest_seed_reasons(
            [parse_embedding(row["text_embedding"]) for row in result_rows],
            seed_entries,
        )

        results = [
            {
                "tmdb_id": row["tmdb_id"],
                "content_type": row["content_type"],
                "title": row["title"],
                "poster_path": row.get("poster_path"),
                "score": round(row["score"], 4),
                "reason": reason,
            }
            for row, reason in zip(result_rows, reasons)
        ]
        results.sort(key=lambda r: r["score"], reverse=True)
        return results

    def search_by_text(
        self,
        query_embedding: list[float],
        limit: int = 5,
        min_similarity: float | None = None,
        content_type: str | None = None,
    ) -> list[dict]:
        """Search for items based on raw text embedding (e.g. from a user query).

        When min_similarity is given, candidates scoring below it are dropped
        (calibrated cutoff, see notebooks 03, 07 and 08). When content_type is
        given, only that media type is searched — callers should keep a mixed
        fallback for when the requested type is too rare to fill a pool.
        """
        where_clause = "text_embedding IS NOT NULL"
        params: list = [query_embedding]
        if content_type is not None:
            where_clause += " AND content_type = %s"
            params.append(content_type)
        if min_similarity is not None:
            where_clause += " AND 1 - (text_embedding <=> %s::vector) >= %s"
            params.extend([query_embedding, min_similarity])
        params.extend([query_embedding, limit])

        cursor = self._connection.execute(
            f"""
            SELECT 
                tmdb_id, content_type, title, poster_path, text_document,
                1 - (text_embedding <=> %s::vector) AS score
            FROM catalog_items
            WHERE {where_clause}
            ORDER BY text_embedding <=> %s::vector
            LIMIT %s
            """,
            tuple(params),
        )
        results = [
            {
                "tmdb_id": row["tmdb_id"],
                "content_type": row["content_type"],
                "title": row["title"],
                "poster_path": row.get("poster_path"),
                "text_document": row["text_document"],
                "score": round(row["score"], 4),
            }
            for row in cursor.fetchall()
        ]
        results.sort(key=lambda r: r["score"], reverse=True)
        return results

    def get_catalog_analytics(
        self,
        content_type: str | None = None,
        start_year: int | None = None,
        end_year: int | None = None,
        min_votes: int = 0,
    ) -> dict:
        """
        Aggregate catalog analytics (genre distribution, rating trends by year, popularity leaders).
        """
        from app.services.embedder import GENRE_MAP

        where_clauses = ["1=1"]
        params: list = []

        if content_type:
            where_clauses.append("content_type = %s")
            params.append(content_type)
        if min_votes > 0:
            where_clauses.append("COALESCE(vote_count, 0) >= %s")
            params.append(min_votes)
        if start_year:
            where_clauses.append("SUBSTRING(release_date, 1, 4) >= %s")
            params.append(str(start_year))
        if end_year:
            where_clauses.append("SUBSTRING(release_date, 1, 4) <= %s")
            params.append(str(end_year))

        where_sql = " AND ".join(where_clauses)

        # 1. Total items and content type breakdown
        summary_cur = self._connection.execute(
            f"""
            SELECT 
                COUNT(*) AS total_items,
                COUNT(*) FILTER (WHERE content_type = 'movie') AS movie_count,
                COUNT(*) FILTER (WHERE content_type = 'tv') AS tv_count,
                ROUND(AVG(vote_average)::numeric, 2) AS avg_vote,
                ROUND(AVG(popularity)::numeric, 2) AS avg_pop
            FROM catalog_items
            WHERE {where_sql}
            """,
            tuple(params),
        )
        sum_row = summary_cur.fetchone()
        total_items = sum_row["total_items"] if sum_row else 0
        movie_count = sum_row["movie_count"] if sum_row else 0
        tv_count = sum_row["tv_count"] if sum_row else 0
        avg_vote = float(sum_row["avg_vote"]) if sum_row and sum_row["avg_vote"] is not None else 0.0
        avg_pop = float(sum_row["avg_pop"]) if sum_row and sum_row["avg_pop"] is not None else 0.0

        # 2. Genre distribution
        genre_cur = self._connection.execute(
            f"""
            SELECT 
                g.genre_id,
                COUNT(*) AS item_count,
                ROUND(AVG(c.vote_average)::numeric, 2) AS avg_rating
            FROM catalog_item_genres g
            JOIN catalog_items c ON c.tmdb_id = g.catalog_tmdb_id AND c.content_type = g.content_type
            WHERE {where_sql.replace('content_type', 'c.content_type').replace('vote_count', 'c.vote_count').replace('release_date', 'c.release_date')}
            GROUP BY g.genre_id
            ORDER BY item_count DESC
            LIMIT 20
            """,
            tuple(params),
        )
        genre_dist = []
        for r in genre_cur.fetchall():
            gid = r["genre_id"]
            genre_dist.append(
                {
                    "genre_id": gid,
                    "genre_name": GENRE_MAP.get(gid, f"Genre {gid}"),
                    "count": r["item_count"],
                    "avg_rating": float(r["avg_rating"]) if r["avg_rating"] is not None else 0.0,
                }
            )

        # 3. Rating & Popularity Trends by Release Year
        year_cur = self._connection.execute(
            f"""
            SELECT 
                SUBSTRING(release_date, 1, 4)::int AS release_year,
                COUNT(*) AS count,
                ROUND(AVG(vote_average)::numeric, 2) AS avg_rating,
                ROUND(AVG(popularity)::numeric, 2) AS avg_popularity
            FROM catalog_items
            WHERE {where_sql} AND release_date ~ '^[0-9]{{4}}'
            GROUP BY release_year
            ORDER BY release_year ASC
            LIMIT 50
            """,
            tuple(params),
        )
        year_trends = [
            {
                "year": r["release_year"],
                "count": r["count"],
                "avg_rating": float(r["avg_rating"]) if r["avg_rating"] is not None else 0.0,
                "avg_popularity": float(r["avg_popularity"]) if r["avg_popularity"] is not None else 0.0,
            }
            for r in year_cur.fetchall()
        ]

        # 4. Top 10 popularity leaders
        pop_cur = self._connection.execute(
            f"""
            SELECT 
                tmdb_id, content_type, title, popularity, vote_average, vote_count, release_date, poster_path
            FROM catalog_items
            WHERE {where_sql}
            ORDER BY popularity DESC
            LIMIT 10
            """,
            tuple(params),
        )
        popularity_leaders = [
            {
                "tmdb_id": r["tmdb_id"],
                "content_type": r["content_type"],
                "title": r["title"],
                "popularity": round(r["popularity"], 2) if r["popularity"] is not None else 0.0,
                "vote_average": round(r["vote_average"], 2) if r["vote_average"] is not None else 0.0,
                "vote_count": r["vote_count"] or 0,
                "release_date": r["release_date"],
                "poster_path": r["poster_path"],
            }
            for r in pop_cur.fetchall()
        ]

        return {
            "summary": {
                "total_items": total_items,
                "movie_count": movie_count,
                "tv_count": tv_count,
                "avg_vote_average": avg_vote,
                "avg_popularity": avg_pop,
            },
            "genre_distribution": genre_dist,
            "release_year_trends": year_trends,
            "popularity_leaders": popularity_leaders,
            "metadata": {
                "data_source": "tmdb_catalog_batch",
                "filters": {
                    "content_type": content_type,
                    "start_year": start_year,
                    "end_year": end_year,
                    "min_votes": min_votes,
                },
            },
        }
