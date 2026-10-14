from __future__ import annotations

import logging
from typing import Any

import psycopg

logger = logging.getLogger("cinebox.ingest_queue")


class IngestQueueRepository:
    def __init__(self, connection: psycopg.Connection, table_name: str = "ingest_queue") -> None:
        if not table_name.isidentifier():
            raise ValueError(f"Invalid table name: {table_name}")
        self._connection = connection
        self._table = table_name

    def init_schema(self) -> None:
        """Initializes the ingest_queue table and indexes if they do not exist."""
        sql = f"""
            CREATE TABLE IF NOT EXISTS {self._table} (
                tmdb_id BIGINT NOT NULL,
                content_type VARCHAR(10) NOT NULL CHECK (content_type IN ('movie', 'tv')),
                popularity REAL NOT NULL DEFAULT 0.0,
                status VARCHAR(20) NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'in_progress', 'done', 'skipped', 'failed')),
                attempts INTEGER NOT NULL DEFAULT 0,
                last_error TEXT,
                skip_reason TEXT,
                enqueued_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
                claimed_at TIMESTAMP WITH TIME ZONE,
                processed_at TIMESTAMP WITH TIME ZONE,
                PRIMARY KEY (tmdb_id, content_type)
            );

            CREATE INDEX IF NOT EXISTS idx_{self._table}_status_pop
                ON {self._table} (status, popularity DESC);
        """
        with self._connection.cursor() as cur:
            cur.execute(sql)
        if hasattr(self._connection, "commit") and not getattr(self._connection, "autocommit", False):
            self._connection.commit()

    def enqueue_candidates(self, candidates: list[dict[str, Any]], batch_size: int = 2000) -> int:
        """
        Inserts new candidate titles into the ingestion queue.
        Duplicates (by tmdb_id, content_type) are ignored.
        Returns the number of newly queued items.
        """
        if not candidates:
            return 0

        inserted_count = 0
        sql = f"""
            INSERT INTO {self._table} (tmdb_id, content_type, popularity, status)
            VALUES (%s, %s, %s, 'pending')
            ON CONFLICT (tmdb_id, content_type) DO NOTHING
        """

        for i in range(0, len(candidates), batch_size):
            chunk = candidates[i : i + batch_size]
            params = [
                (
                    int(c["tmdb_id"]),
                    str(c["content_type"]).lower(),
                    float(c.get("popularity", 0.0)),
                )
                for c in chunk
            ]
            with self._connection.cursor() as cur:
                cur.executemany(sql, params)
                inserted_count += cur.rowcount
            self._connection.commit()

        return inserted_count

    def claim_next_batch(self, limit: int = 100) -> list[dict[str, Any]]:
        """
        Safely claims the next batch of pending candidate titles ordered by popularity.
        Uses FOR UPDATE SKIP LOCKED for high-concurrency worker safety.
        Marks claimed items as 'in_progress' and increments attempts.
        """
        if limit <= 0:
            return []

        sql = f"""
            WITH next_batch AS (
                SELECT tmdb_id, content_type
                FROM {self._table}
                WHERE status = 'pending'
                ORDER BY popularity DESC
                LIMIT %s
                FOR UPDATE SKIP LOCKED
            )
            UPDATE {self._table} q
            SET status = 'in_progress',
                claimed_at = CURRENT_TIMESTAMP,
                attempts = q.attempts + 1
            FROM next_batch b
            WHERE q.tmdb_id = b.tmdb_id AND q.content_type = b.content_type
            RETURNING q.tmdb_id, q.content_type, q.popularity, q.attempts, q.status
        """
        with self._connection.cursor() as cur:
            cur.execute(sql, (limit,))
            rows = cur.fetchall()
            self._connection.commit()
            if rows and isinstance(rows[0], dict):
                return list(rows)
            # Tuple fallback if connection doesn't use dict_row
            desc = [d[0] for d in cur.description] if cur.description else []
            return [dict(zip(desc, r)) for r in rows]

    def mark_done(self, tmdb_id: int, content_type: str) -> None:
        """Marks a candidate item as successfully ingested."""
        sql = f"""
            UPDATE {self._table}
            SET status = 'done',
                processed_at = CURRENT_TIMESTAMP,
                last_error = NULL
            WHERE tmdb_id = %s AND content_type = %s
        """
        self._connection.execute(sql, (tmdb_id, content_type))
        self._connection.commit()

    def mark_skipped(self, tmdb_id: int, content_type: str, reason: str) -> None:
        """Marks a candidate item as skipped (e.g. short overview, non-English, adult)."""
        sql = f"""
            UPDATE {self._table}
            SET status = 'skipped',
                skip_reason = %s,
                processed_at = CURRENT_TIMESTAMP
            WHERE tmdb_id = %s AND content_type = %s
        """
        self._connection.execute(sql, (reason, tmdb_id, content_type))
        self._connection.commit()

    def mark_failed(
        self, tmdb_id: int, content_type: str, error: str, max_attempts: int = 5
    ) -> None:
        """
        Marks an item failure. If attempts < max_attempts, returns status to 'pending'
        so it can be retried later. Otherwise permanently marks as 'failed'.
        """
        sql = f"""
            UPDATE {self._table}
            SET status = CASE WHEN attempts >= %s THEN 'failed' ELSE 'pending' END,
                last_error = %s,
                processed_at = CASE WHEN attempts >= %s THEN CURRENT_TIMESTAMP ELSE processed_at END
            WHERE tmdb_id = %s AND content_type = %s
        """
        self._connection.execute(sql, (max_attempts, error, max_attempts, tmdb_id, content_type))
        self._connection.commit()

    def reset_stale_in_progress(self, stale_minutes: int = 30) -> int:
        """
        Resets orphaned 'in_progress' rows whose workers crashed or timed out.
        Returns the number of rows restored to 'pending'.
        """
        sql = f"""
            UPDATE {self._table}
            SET status = 'pending',
                claimed_at = NULL
            WHERE status = 'in_progress'
              AND claimed_at < CURRENT_TIMESTAMP - make_interval(mins => %s)
        """
        with self._connection.cursor() as cur:
            cur.execute(sql, (stale_minutes,))
            count = cur.rowcount
            self._connection.commit()
            return count

    def get_status_counts(self) -> dict[str, int]:
        """Returns the count of candidate items in each lifecycle state."""
        counts = {
            "pending": 0,
            "in_progress": 0,
            "done": 0,
            "skipped": 0,
            "failed": 0,
        }
        sql = f"""
            SELECT status, COUNT(*) AS count
            FROM {self._table}
            GROUP BY status
        """
        with self._connection.cursor() as cur:
            cur.execute(sql)
            for row in cur.fetchall():
                status = row["status"] if isinstance(row, dict) else row[0]
                cnt = row["count"] if isinstance(row, dict) else row[1]
                counts[status] = cnt
        return counts
