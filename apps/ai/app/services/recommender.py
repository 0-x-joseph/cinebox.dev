"""Hybrid content and collaborative recommendation service."""

from __future__ import annotations

from typing import Any

from app.repositories.catalog import CatalogRepository
from app.repositories.interaction import InteractionRepository


class HybridRecommenderService:
    MIN_PLATFORM_INTERACTIONS = 50
    MIN_PLATFORM_USERS = 5
    MIN_USER_INTERACTIONS_FOR_HYBRID = 3

    def __init__(
        self,
        catalog_repository: CatalogRepository,
        interaction_repository: InteractionRepository,
    ) -> None:
        self.catalog_repo = catalog_repository
        self.interaction_repo = interaction_repository

    def is_platform_sufficient(self) -> bool:
        """Check if platform data meets statistical sufficiency guard."""
        stats = self.interaction_repo.get_platform_stats()
        return (
            stats["total_positive_interactions"] >= self.MIN_PLATFORM_INTERACTIONS
            and stats["distinct_active_users"] >= self.MIN_PLATFORM_USERS
        )

    def recommend_for_you(
        self,
        user_id: str,
        limit: int = 10,
        offset: int = 0,
    ) -> dict[str, Any]:
        """
        Generate personalized recommendations for a user blending content-based
        and collaborative filtering signals with statistical guardrails.
        """
        user_interactions = self.interaction_repo.get_user_interactions(user_id, limit=100)
        seen_keys = self.interaction_repo.get_user_interacted_keys(user_id)

        # Filter positive interactions (weight > 0)
        positive_interactions = [i for i in user_interactions if i["weight"] > 0]
        n_interactions = len(positive_interactions)

        # 1. Pure Cold Start (N = 0)
        if n_interactions == 0:
            results = self.catalog_repo.get_popular_items(
                limit=limit, offset=offset, exclude_keys=seen_keys
            )
            return {"results": results, "source": "popular-fallback"}

        # Check platform-level statistical sufficiency guard
        platform_ok = self.is_platform_sufficient()

        # 2. Early Cold-Start / Thin Platform Data (1 <= N < 3 or Platform Insufficient)
        if n_interactions < self.MIN_USER_INTERACTIONS_FOR_HYBRID or not platform_ok:
            results = self.catalog_repo.recommend_by_profile_embedding(
                positive_interactions,
                exclude_keys=seen_keys,
                limit=limit,
                offset=offset,
            )
            return {"results": results, "source": "content-based"}

        # 3. Hybrid / Established Users (N >= 3 and Platform Sufficient)
        # Weighting curve: scales alpha_behavior from 0.0 at N=3 to 0.7 at N=10 (capped at 0.7)
        if n_interactions >= 10:
            alpha_behavior = 0.7
        else:
            alpha_behavior = ((n_interactions - 3) / 7.0) * 0.7
        alpha_content = 1.0 - alpha_behavior

        # Top recent positive seeds for co-occurrence query
        seed_items = [(i["tmdb_id"], i["content_type"]) for i in positive_interactions[:10]]

        # Query candidates from both engines
        candidate_limit = max(50, (limit + offset) * 3)
        cf_candidates = self.interaction_repo.get_item_cooccurrences(
            seed_items=seed_items,
            exclude_user_id=user_id,
            min_support=2,
            limit=candidate_limit,
        )
        content_candidates = self.catalog_repo.recommend_by_profile_embedding(
            positive_interactions,
            exclude_keys=seen_keys,
            limit=candidate_limit,
            offset=0,
        )

        # Index candidates by composite key (tmdb_id, content_type)
        candidate_pool: dict[tuple[int, str], dict[str, Any]] = {}

        # Process content candidates
        for item in content_candidates:
            key = (item["tmdb_id"], item["content_type"])
            if key in seen_keys:
                continue
            candidate_pool[key] = {
                "tmdb_id": item["tmdb_id"],
                "content_type": item["content_type"],
                "title": item["title"],
                "poster_path": item.get("poster_path"),
                "content_score": float(item.get("score", 0.0)),
                "cf_score": 0.0,
                "reason": item.get("reason", "Based on your watch history"),
            }

        # Process CF candidates
        cf_contributed = False
        for item in cf_candidates:
            key = (item["tmdb_id"], item["content_type"])
            if key in seen_keys:
                continue
            cf_contributed = True
            if key not in candidate_pool:
                candidate_pool[key] = {
                    "tmdb_id": item["tmdb_id"],
                    "content_type": item["content_type"],
                    "title": item["title"],
                    "poster_path": item.get("poster_path"),
                    "content_score": 0.0,
                    "cf_score": float(item.get("score", 0.0)),
                    "reason": item.get("reason", f"Users who enjoyed {item.get('seed_title', 'movies')} also liked this"),
                }
            else:
                candidate_pool[key]["cf_score"] = float(item.get("score", 0.0))
                if not candidate_pool[key].get("poster_path"):
                    candidate_pool[key]["poster_path"] = item.get("poster_path")
                # Prioritize CF reason if behavior signal is strong enough
                if alpha_behavior >= 0.35:
                    candidate_pool[key]["reason"] = item.get("reason", candidate_pool[key]["reason"])

        # Compute blended score for all candidates
        blended_list = []
        for key, candidate in candidate_pool.items():
            final_score = (
                alpha_behavior * candidate["cf_score"]
                + alpha_content * candidate["content_score"]
            )
            blended_list.append(
                {
                    "tmdb_id": candidate["tmdb_id"],
                    "content_type": candidate["content_type"],
                    "title": candidate["title"],
                    "poster_path": candidate.get("poster_path"),
                    "score": round(final_score, 4),
                    "reason": candidate["reason"],
                }
            )

        # Sort by final blended score descending
        blended_list.sort(key=lambda x: x["score"], reverse=True)
        paginated_results = blended_list[offset : offset + limit]

        # If blended candidates are empty (e.g., small catalog or no match), fallback to content-based or popular
        if not paginated_results:
            results = self.catalog_repo.get_popular_items(
                limit=limit, offset=offset, exclude_keys=seen_keys
            )
            return {"results": results, "source": "popular-fallback"}

        source = "hybrid" if cf_contributed else "content-based"
        return {"results": paginated_results, "source": source}
