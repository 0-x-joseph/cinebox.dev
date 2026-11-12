"""Shared bucket tie-breaking for profile feature construction."""

from __future__ import annotations

from app.services.interaction_weights import BUCKET_WEIGHTS

# Explicit feedback wins a tie against an implicit view on the same title.
BUCKET_TIE_PRIORITY = {
    "rate_high": 7,
    "like": 6,
    "watchlist": 5,
    "rate_mid": 4,
    "view": 3,
    "rate_low": 2,
    "dislike": 1,
}


def bucket_rank(bucket: str) -> tuple[float, int]:
    """Rank a bucket by absolute production weight, then explicitness."""
    return (abs(BUCKET_WEIGHTS[bucket]), BUCKET_TIE_PRIORITY[bucket])
