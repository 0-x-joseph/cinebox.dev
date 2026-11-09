"""Interaction persistence and user taste analytics."""

from __future__ import annotations

from typing import Any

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


# -----------------------------------------------------------------------
# Interaction weights
# -----------------------------------------------------------------------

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

    # -----------------------------------------------------------------------
    # Writes
    # -----------------------------------------------------------------------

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

    # -----------------------------------------------------------------------
    # Reads and co-occurrence
    # -----------------------------------------------------------------------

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

    # -----------------------------------------------------------------------
    # User analytics
    # -----------------------------------------------------------------------

    def get_user_genre_affinity(self, user_id: str, limit: int = 10) -> list[dict[str, Any]]:
        """Return aggregated genre affinity scores for a user ordered by highest affinity."""
        cursor = self._connection.execute(
            """
            SELECT 
                g.genre_id,
                SUM(CASE 
                    WHEN i.action = 'like' THEN 2.0
                    WHEN i.action = 'rate' AND i.rating_value >= 7.0 THEN i.rating_value / 4.0
                    WHEN i.action = 'watchlist' THEN 1.0
                    ELSE 0.5 END) AS affinity_score
            FROM interactions i
            JOIN catalog_item_genres g 
                ON g.catalog_tmdb_id = i.tmdb_id AND g.content_type = i.content_type
            WHERE i.user_id = %s 
              AND (i.action IN ('like', 'watchlist') OR (i.action = 'rate' AND i.rating_value >= 6.0))
            GROUP BY g.genre_id
            ORDER BY affinity_score DESC
            LIMIT %s;
            """,
            (user_id, limit),
        )
        rows = cursor.fetchall()
        total_affinity = sum(float(r["affinity_score"]) for r in rows) if rows else 0.0
        results = []
        for r in rows:
            score = round(float(r["affinity_score"]), 2)
            share = round((score / total_affinity * 100.0), 1) if total_affinity > 0 else 0.0
            results.append(
                {
                    "genre_id": int(r["genre_id"]),
                    "affinity_score": score,
                    "share_percentage": share,
                }
            )
        return results

    def get_user_rating_distribution(self, user_id: str) -> list[dict[str, Any]]:
        """Return histogram of ratings given by user on 0-10 scale."""
        cursor = self._connection.execute(
            """
            SELECT 
                ROUND(rating_value)::INTEGER AS rating_bucket,
                COUNT(*) AS count
            FROM interactions
            WHERE user_id = %s AND action = 'rate' AND rating_value IS NOT NULL
            GROUP BY rating_bucket
            ORDER BY rating_bucket DESC;
            """,
            (user_id,),
        )
        rows = cursor.fetchall()
        total_rated = sum(int(r["count"]) for r in rows) if rows else 0
        results = []
        for r in rows:
            cnt = int(r["count"])
            pct = round((cnt / total_rated * 100.0), 1) if total_rated > 0 else 0.0
            results.append(
                {
                    "rating_bucket": int(r["rating_bucket"]),
                    "count": cnt,
                    "percentage": pct,
                }
            )
        return results

    def get_user_decade_breakdown(self, user_id: str, limit: int = 10) -> list[dict[str, Any]]:
        """Return release decades distribution of movies/shows consumed by the user."""
        cursor = self._connection.execute(
            """
            SELECT 
                (FLOOR(SUBSTRING(c.release_date, 1, 4)::INTEGER / 10) * 10)::INTEGER AS decade,
                COUNT(*) AS count
            FROM interactions i
            JOIN catalog_items c ON c.tmdb_id = i.tmdb_id AND c.content_type = i.content_type
            WHERE i.user_id = %s 
              AND i.action IN ('view', 'like', 'watchlist', 'rate')
              AND c.release_date IS NOT NULL
              AND c.release_date ~ '^[0-9]{4}'
            GROUP BY decade
            ORDER BY decade ASC
            LIMIT %s;
            """,
            (user_id, limit),
        )
        rows = cursor.fetchall()
        total_items = sum(int(r["count"]) for r in rows) if rows else 0
        results = []
        for r in rows:
            cnt = int(r["count"])
            pct = round((cnt / total_items * 100.0), 1) if total_items > 0 else 0.0
            results.append(
                {
                    "decade": f"{int(r['decade'])}s",
                    "count": cnt,
                    "percentage": pct,
                }
            )
        return results

    def get_user_activity_summary(self, user_id: str) -> dict[str, Any]:
        """Return activity counters and full action breakdown for a user."""
        cursor = self._connection.execute(
            """
            SELECT 
                COUNT(*) AS total_events,
                COUNT(DISTINCT (tmdb_id, content_type)) AS unique_titles,
                COUNT(*) FILTER (WHERE action = 'view') AS total_views,
                COUNT(*) FILTER (WHERE action = 'like') AS total_likes,
                COUNT(*) FILTER (WHERE action = 'dislike') AS total_dislikes,
                COUNT(*) FILTER (WHERE action = 'rate') AS total_ratings,
                COUNT(*) FILTER (WHERE action = 'watchlist') AS total_watchlist,
                COUNT(*) FILTER (WHERE action = 'search_query') AS total_searches,
                COUNT(*) FILTER (WHERE action = 'removed_watchlist') AS total_watchlist_removed,
                AVG(rating_value) FILTER (WHERE action = 'rate') AS average_rating
            FROM interactions
            WHERE user_id = %s;
            """,
            (user_id,),
        )
        row = cursor.fetchone()

        cur2 = self._connection.execute(
            """
            SELECT action, COUNT(*) AS count
            FROM interactions
            WHERE user_id = %s
            GROUP BY action
            ORDER BY count DESC;
            """,
            (user_id,),
        )
        breakdown = {r["action"]: int(r["count"]) for r in cur2.fetchall()}

        return {
            "total_events": int(row["total_events"] or 0),
            "unique_titles": int(row["unique_titles"] or 0),
            "total_views": int(row["total_views"] or 0),
            "total_likes": int(row["total_likes"] or 0),
            "total_dislikes": int(row["total_dislikes"] or 0),
            "total_ratings": int(row["total_ratings"] or 0),
            "total_watchlist": int(row["total_watchlist"] or 0),
            "total_searches": int(row["total_searches"] or 0),
            "total_watchlist_removed": int(row["total_watchlist_removed"] or 0),
            "average_rating": round(float(row["average_rating"]), 2) if row["average_rating"] is not None else None,
            "action_breakdown": breakdown,
        }

    def get_user_content_type_breakdown(self, user_id: str) -> dict[str, Any]:
        """Return distribution of interactions between movies and TV shows."""
        cursor = self._connection.execute(
            """
            SELECT 
                content_type,
                COUNT(*) AS count
            FROM interactions
            WHERE user_id = %s
            GROUP BY content_type;
            """,
            (user_id,),
        )
        counts = {r["content_type"]: int(r["count"]) for r in cursor.fetchall()}
        total = sum(counts.values())
        movie_count = counts.get("movie", 0)
        tv_count = counts.get("tv", 0)
        movie_pct = round((movie_count / total * 100.0), 1) if total > 0 else 0.0
        tv_pct = round((tv_count / total * 100.0), 1) if total > 0 else 0.0

        if total == 0:
            preferred = None
        elif movie_pct >= 60.0:
            preferred = "movie"
        elif tv_pct >= 60.0:
            preferred = "tv"
        else:
            preferred = "balanced"

        return {
            "total_items": total,
            "movie": {"count": movie_count, "percentage": movie_pct},
            "tv": {"count": tv_count, "percentage": tv_pct},
            "preferred_type": preferred,
        }

    def get_user_critic_divergence(self, user_id: str) -> dict[str, Any]:
        """
        Compare user's rating tendencies against catalog consensus (TMDB vote_average).
        Returns divergence delta (user_avg - catalog_avg) and critic persona label.
        """
        cursor = self._connection.execute(
            """
            SELECT 
                COUNT(*) AS rated_count,
                AVG(i.rating_value) AS user_avg,
                AVG(c.vote_average) AS catalog_avg
            FROM interactions i
            JOIN catalog_items c ON i.tmdb_id = c.tmdb_id AND i.content_type = c.content_type
            WHERE i.user_id = %s 
              AND i.action = 'rate' 
              AND i.rating_value IS NOT NULL
              AND c.vote_average > 0;
            """,
            (user_id,),
        )
        row = cursor.fetchone()
        count = int(row["rated_count"] or 0)
        if count == 0:
            return {
                "rated_titles_count": 0,
                "user_average": None,
                "catalog_average": None,
                "divergence_delta": 0.0,
                "critic_persona": "Unrated Explorer",
            }

        user_avg = round(float(row["user_avg"]), 2)
        catalog_avg = round(float(row["catalog_avg"]), 2)
        delta = round(user_avg - catalog_avg, 2)

        if delta > 1.0:
            persona = "Generous Enthusiast"
        elif delta >= 0.3:
            persona = "Optimistic Viewer"
        elif delta > -0.3:
            persona = "Consensus Aligned"
        elif delta >= -1.0:
            persona = "Selective Critic"
        else:
            persona = "Tough Critic"

        return {
            "rated_titles_count": count,
            "user_average": user_avg,
            "catalog_average": catalog_avg,
            "divergence_delta": delta,
            "critic_persona": persona,
        }

    def get_user_temporal_patterns(self, user_id: str) -> dict[str, Any]:
        """
        Analyze when the user is most active across day-periods and days of the week.
        """
        cursor = self._connection.execute(
            """
            SELECT 
                EXTRACT(HOUR FROM created_at)::INTEGER AS hour,
                TRIM(TO_CHAR(created_at, 'Day')) AS day_of_week,
                COUNT(*) AS count
            FROM interactions
            WHERE user_id = %s
            GROUP BY hour, day_of_week;
            """,
            (user_id,),
        )
        rows = cursor.fetchall()
        if not rows:
            return {
                "total_events": 0,
                "peak_time_of_day": None,
                "peak_day_of_week": None,
                "time_of_day_breakdown": {
                    "morning": {"count": 0, "percentage": 0.0},
                    "afternoon": {"count": 0, "percentage": 0.0},
                    "evening": {"count": 0, "percentage": 0.0},
                    "night": {"count": 0, "percentage": 0.0},
                },
                "day_of_week_breakdown": {},
            }

        total_events = sum(int(r["count"]) for r in rows)
        periods = {"morning": 0, "afternoon": 0, "evening": 0, "night": 0}
        day_counts: dict[str, int] = {}

        for r in rows:
            hr = int(r["hour"])
            cnt = int(r["count"])
            day = str(r["day_of_week"])
            day_counts[day] = day_counts.get(day, 0) + cnt

            if 5 <= hr < 12:
                periods["morning"] += cnt
            elif 12 <= hr < 18:
                periods["afternoon"] += cnt
            elif 18 <= hr < 23:
                periods["evening"] += cnt
            else:
                periods["night"] += cnt

        period_breakdown = {
            p: {
                "count": c,
                "percentage": round(c / total_events * 100.0, 1) if total_events > 0 else 0.0,
            }
            for p, c in periods.items()
        }

        peak_period = max(periods.items(), key=lambda x: x[1])[0]
        period_labels = {
            "morning": "Morning Explorer",
            "afternoon": "Afternoon Streamer",
            "evening": "Prime-Time Viewer",
            "night": "Night Owl",
        }
        peak_label = period_labels.get(peak_period, "Prime-Time Viewer")
        peak_day = max(day_counts.items(), key=lambda x: x[1])[0] if day_counts else None

        return {
            "total_events": total_events,
            "peak_time_of_day": peak_label,
            "peak_day_of_week": peak_day,
            "time_of_day_breakdown": period_breakdown,
            "day_of_week_breakdown": day_counts,
        }

