"""Catalog, operational and user taste analytics."""

from __future__ import annotations

import csv
import io
import json
import logging
from datetime import datetime, timezone
from typing import Any, Literal

from app.core.config import Settings
from app.core.telemetry import TelemetryCollector
from app.repositories.catalog import CatalogRepository
from app.repositories.interaction import InteractionRepository
from app.services.embedder import GENRE_MAP
from app.services.rate_limiter import RateLimiter

logger = logging.getLogger("cinebox.analytics")


class AnalyticsService:
    def __init__(
        self,
        catalog_repo: CatalogRepository,
        interaction_repo: InteractionRepository,
        settings: Settings,
    ) -> None:
        self.catalog_repo = catalog_repo
        self.interaction_repo = interaction_repo
        self.settings = settings
        self.rate_limiter = RateLimiter(settings)
        self.telemetry = TelemetryCollector.get_instance()

    # -----------------------------------------------------------------------
    # Catalog analytics
    # -----------------------------------------------------------------------

    def get_catalog_analytics(
        self,
        content_type: str | None = None,
        start_year: int | None = None,
        end_year: int | None = None,
        min_votes: int = 0,
    ) -> dict[str, Any]:
        """Fetch catalog metrics (genres, release trends, popularity leaders) with Redis caching."""
        cache_key = f"cache:analytics:catalog:{content_type or 'all'}:{start_year or 'none'}:{end_year or 'none'}:{min_votes}"
        try:
            cached = self.rate_limiter.redis.get(cache_key)
            if cached:
                return json.loads(cached)
        except Exception as e:
            logger.debug(f"Redis cache lookup failed for analytics: {e}")

        data = self.catalog_repo.get_catalog_analytics(
            content_type=content_type,
            start_year=start_year,
            end_year=end_year,
            min_votes=min_votes,
        )

        try:
            self.rate_limiter.redis.set(cache_key, json.dumps(data), ex=300)
        except Exception as e:
            logger.debug(f"Redis cache store failed for analytics: {e}")

        return data

    def export_catalog_analytics(
        self,
        format: Literal["json", "csv"] = "json",
        content_type: str | None = None,
        start_year: int | None = None,
        end_year: int | None = None,
        min_votes: int = 0,
    ) -> tuple[str, str]:
        """Export catalog analytics data as JSON or CSV formatted string."""
        data = self.get_catalog_analytics(
            content_type=content_type,
            start_year=start_year,
            end_year=end_year,
            min_votes=min_votes,
        )
        if format == "json":
            return json.dumps(data, indent=2), "application/json"

        # CSV Export format: summaries and tables
        output = io.StringIO()
        writer = csv.writer(output)

        # 1. Summary
        writer.writerow(["--- CATALOG SUMMARY ---"])
        writer.writerow(["Metric", "Value"])
        for k, v in data["summary"].items():
            writer.writerow([k, v])
        writer.writerow([])

        # 2. Genre Distribution
        writer.writerow(["--- GENRE DISTRIBUTION ---"])
        writer.writerow(["Genre ID", "Genre Name", "Item Count", "Average Rating"])
        for g in data["genre_distribution"]:
            writer.writerow([g["genre_id"], g["genre_name"], g["count"], g["avg_rating"]])
        writer.writerow([])

        # 3. Release Year Trends
        writer.writerow(["--- RELEASE YEAR TRENDS ---"])
        writer.writerow(["Year", "Count", "Average Rating", "Average Popularity"])
        for y in data["release_year_trends"]:
            writer.writerow([y["year"], y["count"], y["avg_rating"], y["avg_popularity"]])
        writer.writerow([])

        # 4. Popularity Leaders
        writer.writerow(["--- TOP POPULARITY LEADERS ---"])
        writer.writerow(["TMDB ID", "Content Type", "Title", "Popularity", "Vote Average", "Vote Count", "Release Date"])
        for p in data["popularity_leaders"]:
            writer.writerow([p["tmdb_id"], p["content_type"], p["title"], p["popularity"], p["vote_average"], p["vote_count"], p["release_date"]])

        return output.getvalue(), "text/csv"

    # -----------------------------------------------------------------------
    # Operational analytics
    # -----------------------------------------------------------------------

    def get_operational_analytics(self) -> dict[str, Any]:
        """
        Fetch real-time operational telemetry and interaction activity.
        Surfaces rate limiter fail-open state and bypass counts.
        """
        # 1. Telemetry metrics
        telemetry_summary = self.telemetry.get_summary()
        recent_events = self.telemetry.get_recent_events(limit=30)

        # 2. Redis & Rate Limiting Status
        redis_ok = self.rate_limiter.ping()
        rate_limit_status = "active" if redis_ok else "bypassed"
        bypassed_count = self.telemetry.rate_limit_bypassed_count

        # 3. Interaction breakdown
        platform_stats = self.interaction_repo.get_platform_stats()

        # Query action counts
        cursor = self.interaction_repo._connection.execute(
            """
            SELECT action, COUNT(*) AS count
            FROM interactions
            GROUP BY action
            """
        )
        action_counts = {r["action"]: r["count"] for r in cursor.fetchall()}

        return {
            "telemetry": {
                "total_requests": telemetry_summary["total_requests"],
                "status_codes": telemetry_summary["status_codes"],
                "route_counts": telemetry_summary["route_counts"],
                "average_latency_ms": telemetry_summary["average_latency_ms"],
                "error_rate": telemetry_summary["error_rate"],
            },
            "rate_limiting": {
                "status": rate_limit_status,
                "redis_connected": redis_ok,
                "bypassed_requests_count": bypassed_count,
            },
            "interactions": {
                "total_interactions": platform_stats.get("total_positive_interactions", 0),
                "distinct_active_users": platform_stats.get("distinct_active_users", 0),
                "action_breakdown": {
                    "like": action_counts.get("like", 0),
                    "dislike": action_counts.get("dislike", 0),
                    "watchlist": action_counts.get("watchlist", 0),
                    "view": action_counts.get("view", 0),
                    "rate": action_counts.get("rate", 0),
                },
            },
            "recent_events": recent_events,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

    def get_overview(self) -> dict[str, Any]:
        """Unified dashboard overview combining catalog and operations."""
        catalog = self.get_catalog_analytics()
        ops = self.get_operational_analytics()
        return {
            "catalog_summary": catalog["summary"],
            "operational_summary": ops["telemetry"],
            "rate_limiting": ops["rate_limiting"],
            "interaction_summary": ops["interactions"],
            "generated_at": datetime.now(timezone.utc).isoformat(),
        }

    # -----------------------------------------------------------------------
    # User profile analytics
    # -----------------------------------------------------------------------

    def get_user_profile_analytics(self, user_id: str) -> dict[str, Any]:
        """
        Synthesize personal taste profile metrics for a specific user:
        genre affinity, rating distribution, decade breakdown, activity counters,
        and rule-based taste persona/archetype.
        """
        activity = self.interaction_repo.get_user_activity_summary(user_id)
        raw_genres = self.interaction_repo.get_user_genre_affinity(user_id, limit=10)
        genre_affinity = []
        for g in raw_genres:
            gid = g["genre_id"]
            genre_name = GENRE_MAP.get(gid, f"Genre {gid}")
            genre_affinity.append(
                {
                    "genre_id": gid,
                    "genre_name": genre_name,
                    "affinity_score": g["affinity_score"],
                    "share_percentage": g["share_percentage"],
                }
            )

        rating_dist = self.interaction_repo.get_user_rating_distribution(user_id)
        decades = self.interaction_repo.get_user_decade_breakdown(user_id, limit=10)
        content_types = self.interaction_repo.get_user_content_type_breakdown(user_id)
        critic_profile = self.interaction_repo.get_user_critic_divergence(user_id)
        temporal_patterns = self.interaction_repo.get_user_temporal_patterns(user_id)
        engagement = self._compute_engagement_metrics(activity)

        top_genre = genre_affinity[0]["genre_name"] if genre_affinity else None
        taste_persona = self._determine_taste_persona(top_genre, activity["total_events"])

        return {
            "user_id": user_id,
            "taste_persona": taste_persona,
            "top_genre": top_genre,
            "critic_profile": critic_profile,
            "content_type_breakdown": content_types,
            "temporal_patterns": temporal_patterns,
            "engagement_metrics": engagement,
            "activity_summary": activity,
            "genre_affinity": genre_affinity,
            "rating_distribution": rating_dist,
            "decade_breakdown": decades,
            "generated_at": datetime.now(timezone.utc).isoformat(),
        }

    # -----------------------------------------------------------------------
    # Helpers
    # -----------------------------------------------------------------------

    @staticmethod
    def _compute_engagement_metrics(activity: dict[str, Any]) -> dict[str, Any]:
        """Derive engagement rates, discovery funnel, and sentiment scores."""
        total_views = activity.get("total_views", 0)
        total_searches = activity.get("total_searches", 0)
        total_watchlist = activity.get("total_watchlist", 0)
        total_watchlist_removed = activity.get("total_watchlist_removed", 0)
        total_likes = activity.get("total_likes", 0)
        total_dislikes = activity.get("total_dislikes", 0)
        total_ratings = activity.get("total_ratings", 0)

        # Discovery ratio: views generated per search
        discovery_ratio = round(total_views / max(1, total_searches), 2) if total_searches > 0 else None

        # Watchlist retention: percentage of added items that remain unremoved
        if total_watchlist > 0:
            net_watchlist = max(0, total_watchlist - total_watchlist_removed)
            watchlist_retention_rate = round((net_watchlist / total_watchlist) * 100.0, 1)
        else:
            watchlist_retention_rate = None

        # Sentiment approval: likes / (likes + dislikes)
        total_reactions = total_likes + total_dislikes
        if total_reactions > 0:
            sentiment_approval_rate = round((total_likes / total_reactions) * 100.0, 1)
        else:
            sentiment_approval_rate = None

        # Rating completion rate: ratings submitted per viewed title
        if total_views > 0:
            rating_rate = round((total_ratings / total_views) * 100.0, 1)
        else:
            rating_rate = None

        return {
            "discovery_ratio": discovery_ratio,
            "watchlist_retention_rate": watchlist_retention_rate,
            "sentiment_approval_rate": sentiment_approval_rate,
            "rating_completion_rate": rating_rate,
        }

    @staticmethod
    def _determine_taste_persona(top_genre: str | None, total_events: int) -> str:
        """Assign intuitive, rule-based archetype from user's primary taste signal."""
        if total_events == 0 or not top_genre:
            return "Curious Newcomer"
        archetype_map = {
            "Drama": "Dramatic Cinephile",
            "Science Fiction": "Sci-Fi Visionary",
            "Action": "Adrenaline Enthusiast",
            "Animation": "Animation Connoisseur",
            "Horror": "Midnight Screamer",
            "Crime": "Noir Investigator",
            "Comedy": "Joy Seeker",
            "Thriller": "Suspense Seeker",
            "Romance": "Hopeless Romantic",
            "Adventure": "Epic Voyager",
            "Fantasy": "Mythic Dreamer",
            "Documentary": "Truth Seeker",
            "Mystery": "Puzzle Solver",
            "War": "History Chronicler",
            "Western": "Frontier Wanderer",
            "Music": "Rhythm Enthusiast",
            "Family": "Family Curator",
        }
        return archetype_map.get(top_genre, f"{top_genre} Explorer")
