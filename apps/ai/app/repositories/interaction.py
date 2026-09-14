from __future__ import annotations

import psycopg


CORE_RECOMMENDATION_ACTIONS = {"view", "like", "dislike", "watchlist", "rate"}
ANALYTICS_ACTIONS = {
    "search_query",
    "removed_watchlist",
    "liked_review",
    "downvote_comment",
    "edit_review",
    "delete_review",
    "comment",
}
ALL_VALID_ACTIONS = CORE_RECOMMENDATION_ACTIONS | ANALYTICS_ACTIONS


def calculate_interaction_weight(action: str, rating_value: float | None = None) -> float:
    """Compute numerical affinity weight based on action type and optional rating."""
    action_lower = action.lower()
    if action_lower == "like":
        return 3.0
    if action_lower == "watchlist":
        return 2.0
    if action_lower == "view":
        return 1.0
    if action_lower == "dislike":
        return -3.0
    if action_lower == "rate":
        if rating_value is None:
            raise ValueError("rating_value is required for rate interactions")
        if not 0.0 <= rating_value <= 10.0:
            raise ValueError("rating_value must be between 0 and 10")
        if rating_value >= 7.0:
            return 3.0
        if rating_value >= 5.0:
            return 1.0
        return -3.0
    if action_lower in ANALYTICS_ACTIONS:
        return 0.0
    raise ValueError(f"Unsupported interaction action: {action}")


class InteractionRepository:
    def __init__(self, connection: psycopg.Connection) -> None:
        self._connection = connection

    def record_interaction(
        self,
        user_id: str,
        tmdb_id: int,
        content_type: str,
        action: str,
        rating_value: float | None = None,
    ) -> int:
        """Insert a user interaction record and return the inserted ID."""
        cursor = self._connection.execute(
            """
            INSERT INTO interactions (user_id, tmdb_id, content_type, action, rating_value)
            VALUES (%s, %s, %s, %s, %s)
            RETURNING id
            """,
            (user_id, tmdb_id, content_type, action, rating_value),
        )
        self._connection.commit()
        row = cursor.fetchone()
        return row["id"]

    def bulk_insert_interactions(self, records: list[dict]) -> int:
        """Bulk insert interaction records and return the count inserted."""
        if not records:
            return 0
        with self._connection.cursor() as cursor:
            cursor.executemany(
                """
                INSERT INTO interactions (user_id, tmdb_id, content_type, action, rating_value, created_at)
                VALUES (%(user_id)s, %(tmdb_id)s, %(content_type)s, %(action)s, %(rating_value)s, COALESCE(%(created_at)s::timestamp, CURRENT_TIMESTAMP))
                """,
                records,
            )
        self._connection.commit()
        return len(records)

    def get_user_interactions(self, user_id: str, limit: int = 100) -> list[dict]:
        """Fetch user interaction history ordered by most recent first."""
        cursor = self._connection.execute(
            """
            SELECT id, user_id, tmdb_id, content_type, action, rating_value, created_at
            FROM interactions
            WHERE user_id = %s
            ORDER BY created_at DESC
            LIMIT %s
            """,
            (user_id, limit),
        )
        results = []
        for row in cursor.fetchall():
            weight = calculate_interaction_weight(row["action"], row["rating_value"])
            results.append(
                {
                    "id": row["id"],
                    "user_id": row["user_id"],
                    "tmdb_id": row["tmdb_id"],
                    "content_type": row["content_type"],
                    "action": row["action"],
                    "rating_value": row["rating_value"],
                    "weight": weight,
                    "created_at": row["created_at"],
                }
            )
        return results

    def get_user_interacted_keys(self, user_id: str) -> set[tuple[int, str]]:
        """Return set of (tmdb_id, content_type) that user has consumed (view, like, dislike, watchlist, rate)."""
        cursor = self._connection.execute(
            """
            SELECT DISTINCT tmdb_id, content_type
            FROM interactions
            WHERE user_id = %s
              AND action IN ('view', 'like', 'dislike', 'watchlist', 'rate')
            """,
            (user_id,),
        )
        return {(row["tmdb_id"], row["content_type"]) for row in cursor.fetchall()}

    def get_platform_stats(self) -> dict[str, int]:
        """Return platform-wide interaction metrics for statistical sufficiency guard."""
        cursor = self._connection.execute(
            """
            SELECT 
                COUNT(*) FILTER (
                    WHERE action IN ('like', 'watchlist', 'view') 
                       OR (action = 'rate' AND (rating_value >= 5.0 OR rating_value IS NULL))
                ) AS total_positive_interactions,
                COUNT(DISTINCT user_id) AS distinct_active_users
            FROM interactions
            """
        )
        row = cursor.fetchone()
        return {
            "total_positive_interactions": row["total_positive_interactions"] or 0,
            "distinct_active_users": row["distinct_active_users"] or 0,
        }

    def get_item_cooccurrences(
        self,
        seed_items: list[tuple[int, str]],
        exclude_user_id: str | None = None,
        min_support: int = 2,
        limit: int = 20,
    ) -> list[dict]:
        """
        Find items that co-occur with seed_items in other users' positive interactions.
        Enforces a minimum support count (distinct users) to eliminate noisy single-user co-occurrences.
        """
        if not seed_items:
            return []

        seed_clauses = []
        seed_params = []
        for tmdb_id, content_type in seed_items:
            seed_clauses.append("(i1.tmdb_id = %s AND i1.content_type = %s)")
            seed_params.extend([tmdb_id, content_type])

        seed_filter_sql = " OR ".join(seed_clauses)

        params: list[object] = list(seed_params)
        user_exclusion_sql = ""
        if exclude_user_id:
            user_exclusion_sql = "AND i1.user_id != %s"
            params.append(exclude_user_id)

        seed_target_exclusion = []
        for tmdb_id, content_type in seed_items:
            seed_target_exclusion.append("(i2.tmdb_id = %s AND i2.content_type = %s)")
            params.extend([tmdb_id, content_type])
        target_exclusion_sql = "AND NOT (" + " OR ".join(seed_target_exclusion) + ")"

        params.extend([min_support, limit])

        query = f"""
            WITH positive_interactions AS (
                SELECT user_id, tmdb_id, content_type
                FROM interactions
                WHERE action IN ('like', 'watchlist', 'view')
                   OR (action = 'rate' AND (rating_value >= 5.0 OR rating_value IS NULL))
            )
            SELECT 
                i2.tmdb_id,
                i2.content_type,
                c.title,
                COUNT(DISTINCT i2.user_id) AS support_count,
                COUNT(DISTINCT i2.user_id)::FLOAT / (
                    SELECT GREATEST(COUNT(DISTINCT user_id), 1) FROM positive_interactions
                ) AS score,
                i1.tmdb_id AS seed_tmdb_id,
                c_seed.title AS seed_title
            FROM positive_interactions i1
            JOIN positive_interactions i2 ON i1.user_id = i2.user_id
            JOIN catalog_items c ON i2.tmdb_id = c.tmdb_id AND i2.content_type = c.content_type
            JOIN catalog_items c_seed ON i1.tmdb_id = c_seed.tmdb_id AND i1.content_type = c_seed.content_type
            WHERE ({seed_filter_sql})
              {user_exclusion_sql}
              {target_exclusion_sql}
            GROUP BY i2.tmdb_id, i2.content_type, c.title, i1.tmdb_id, c_seed.title
            HAVING COUNT(DISTINCT i2.user_id) >= %s
            ORDER BY support_count DESC, score DESC
            LIMIT %s
        """

        cursor = self._connection.execute(query, tuple(params))
        results = []
        for row in cursor.fetchall():
            results.append(
                {
                    "tmdb_id": row["tmdb_id"],
                    "content_type": row["content_type"],
                    "title": row["title"],
                    "score": round(float(row["score"]), 4),
                    "support_count": row["support_count"],
                    "seed_tmdb_id": row["seed_tmdb_id"],
                    "seed_title": row["seed_title"],
                    "reason": f"Users who enjoyed {row['seed_title']} also liked this",
                }
            )
        return results
