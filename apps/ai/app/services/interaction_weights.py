"""Shared interaction action buckets and heuristic weights."""

from __future__ import annotations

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

# Fixed order used by the calibration artifact and learning-to-rank features.
BUCKET_ORDER = (
    "view",
    "watchlist",
    "like",
    "rate_high",
    "rate_mid",
    "rate_low",
    "dislike",
)

# Current hand-designed production policy. Calibration must not change these
# values until a validated artifact is explicitly promoted.
BUCKET_WEIGHTS = {
    "view": 1.0,
    "watchlist": 2.0,
    "like": 3.0,
    "rate_high": 3.0,
    "rate_mid": 1.0,
    "rate_low": -3.0,
    "dislike": -3.0,
}


def bucket_for(action: str, rating_value: float | None = None) -> str | None:
    """Return the weight bucket for an action, or None for analytics events."""
    action_lower = action.lower()

    if action_lower in {"like", "watchlist", "view", "dislike"}:
        return action_lower

    if action_lower == "rate":
        if rating_value is None:
            raise ValueError("rating_value is required for rate interactions")
        if not 0.0 <= rating_value <= 10.0:
            raise ValueError("rating_value must be between 0 and 10")
        if rating_value >= 7.0:
            return "rate_high"
        if rating_value >= 5.0:
            return "rate_mid"
        return "rate_low"

    if action_lower in ANALYTICS_ACTIONS:
        return None

    raise ValueError(f"Unsupported interaction action: {action}")


def calculate_interaction_weight(
    action: str, rating_value: float | None = None
) -> float:
    """Compute the production affinity weight for one interaction."""
    bucket = bucket_for(action, rating_value)
    if bucket is None:
        return 0.0
    return BUCKET_WEIGHTS[bucket]
