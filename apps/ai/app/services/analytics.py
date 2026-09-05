from __future__ import annotations

import csv
import io
import json
from datetime import datetime, timezone
from typing import Any, Literal

from app.core.config import Settings
from app.core.telemetry import TelemetryCollector
from app.repositories.catalog import CatalogRepository
from app.repositories.interaction import InteractionRepository
from app.services.rate_limiter import RateLimiter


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

    def get_catalog_analytics(
        self,
        content_type: str | None = None,
        start_year: int | None = None,
        end_year: int | None = None,
        min_votes: int = 0,
    ) -> dict[str, Any]:
        """Fetch catalog metrics (genres, release trends, popularity leaders)."""
        return self.catalog_repo.get_catalog_analytics(
            content_type=content_type,
            start_year=start_year,
            end_year=end_year,
            min_votes=min_votes,
        )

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
