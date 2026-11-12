"""Profile-candidate features, weight fitting and unseen-item evaluation."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

import numpy as np
from sklearn.linear_model import LogisticRegression

from app.services.interaction_weights import (
    BUCKET_ORDER,
    BUCKET_WEIGHTS,
    bucket_for,
)
from tools.weight_calibration.buckets import bucket_rank
from tools.weight_calibration.embeddings import center_and_normalize
from tools.weight_calibration.schema import (
    CalibrationEvent,
    CalibrationLabel,
    CatalogItem,
)

POSITIVE_BUCKETS = ("view", "watchlist", "like", "rate_high", "rate_mid")
COLD_START_MAX_PROFILE_ITEMS = 5


@dataclass(frozen=True, slots=True)
class ProfileEntry:
    """One profile title collapsed to its strongest action bucket."""

    tmdb_id: int
    content_type: str
    bucket: str
    embedding: np.ndarray


@dataclass(frozen=True, slots=True)
class FeatureRow:
    """One user-candidate pair used by the offline learner."""

    user_id: str
    tmdb_id: int
    content_type: str
    split: str
    features: tuple[float, ...]
    label: int
    profile_size: int = 0


@dataclass(frozen=True, slots=True)
class WeightFit:
    """Learned coefficients and their recommender-policy mapping."""

    coefficients: dict[str, float]
    weights: dict[str, float]
    scale: float
    intercept: float
    valid_signs: bool


def _normalized_embedding(item: CatalogItem) -> np.ndarray:
    vector = np.asarray(item.text_embedding, dtype=np.float32)
    norm = float(np.linalg.norm(vector))
    return vector / max(norm, 1e-12)


def _catalog_vectors(
    catalog: list[CatalogItem],
) -> dict[tuple[int, str], np.ndarray]:
    keys = [(item.tmdb_id, item.content_type) for item in catalog]
    matrix, _center = center_and_normalize(
        np.asarray([item.text_embedding for item in catalog], dtype=np.float32)
    )
    return {key: matrix[index] for index, key in enumerate(keys)}


def build_profiles(
    events: list[CalibrationEvent],
    catalog: dict[tuple[int, str], CatalogItem],
    cutoff_at: datetime,
    vectors: dict[tuple[int, str], np.ndarray] | None = None,
) -> dict[str, list[ProfileEntry]]:
    """Collapse profile-period events into one strongest bucket per title."""
    if vectors is None:
        vectors = _catalog_vectors(list(catalog.values()))
    profiles: dict[str, dict[tuple[int, str], ProfileEntry]] = {}
    for event in events:
        if event.event_type == "impression" or event.occurred_at > cutoff_at:
            continue
        bucket = bucket_for(event.event_type, event.rating_value)
        if bucket is None:
            continue
        item = catalog.get((event.tmdb_id, event.content_type))
        if item is None:
            continue
        key = (event.tmdb_id, event.content_type)
        current = profiles.setdefault(event.user_id, {}).get(key)
        new_rank = bucket_rank(bucket)
        current_rank = bucket_rank(current.bucket) if current is not None else None
        if current is None or new_rank > current_rank:
            profiles[event.user_id][key] = ProfileEntry(
                tmdb_id=event.tmdb_id,
                content_type=event.content_type,
                bucket=bucket,
                embedding=vectors[key],
            )
    return {user_id: list(entries.values()) for user_id, entries in profiles.items()}


def candidate_features(
    profile: list[ProfileEntry],
    candidate: CatalogItem,
    candidate_vector: np.ndarray | None = None,
) -> tuple[float, ...]:
    """Return profile-to-candidate cosine sums for the seven action buckets."""
    if candidate_vector is None:
        candidate_vector = _normalized_embedding(candidate)
    values = {bucket: 0.0 for bucket in BUCKET_ORDER}
    for entry in profile:
        values[entry.bucket] += float(np.dot(entry.embedding, candidate_vector))
    return tuple(values[bucket] for bucket in BUCKET_ORDER)


def unseen_candidate_rate(
    events: list[CalibrationEvent],
    catalog: list[CatalogItem],
    cutoff_at: datetime,
    labels: list[CalibrationLabel] | None = None,
) -> float:
    """Return the fraction of future candidates absent from their user profile."""
    catalog_map = {(item.tmdb_id, item.content_type): item for item in catalog}
    vectors = _catalog_vectors(catalog)
    profiles = build_profiles(events, catalog_map, cutoff_at, vectors)
    profile_keys = {
        user_id: {(entry.tmdb_id, entry.content_type) for entry in entries}
        for user_id, entries in profiles.items()
    }
    candidate_count = 0
    seen_count = 0
    for event in events:
        if event.event_type != "impression" or event.occurred_at <= cutoff_at:
            continue
        candidate_count += 1
        if (event.tmdb_id, event.content_type) in profile_keys.get(event.user_id, set()):
            seen_count += 1
    for label in labels or []:
        candidate_count += 1
        if (label.tmdb_id, label.content_type) in profile_keys.get(label.user_id, set()):
            seen_count += 1
    return 1.0 - (seen_count / candidate_count) if candidate_count else 0.0


def build_feature_rows(
    events: list[CalibrationEvent],
    labels: list[CalibrationLabel],
    catalog: list[CatalogItem],
    user_splits: dict[str, str],
    cutoff_at: datetime,
) -> list[FeatureRow]:
    """Build unseen-candidate rows from future impressions and labels."""
    catalog_map = {(item.tmdb_id, item.content_type): item for item in catalog}
    vectors = _catalog_vectors(catalog)
    profiles = build_profiles(events, catalog_map, cutoff_at, vectors)
    positive_keys = {
        (label.user_id, label.tmdb_id, label.content_type)
        for label in labels
    }
    for label in labels:
        profile_keys = {
            (entry.tmdb_id, entry.content_type)
            for entry in profiles.get(label.user_id, [])
        }
        if (label.tmdb_id, label.content_type) in profile_keys:
            raise ValueError(
                f"seen item leaked into positive labels for {label.user_id}: "
                f"{label.tmdb_id}:{label.content_type}"
            )

    candidates: dict[str, set[tuple[int, str]]] = {}
    for event in events:
        if event.event_type != "impression" or event.occurred_at <= cutoff_at:
            continue
        key = (event.tmdb_id, event.content_type)
        candidates.setdefault(event.user_id, set()).add(key)

    rows: list[FeatureRow] = []
    for user_id, candidate_keys in candidates.items():
        profile = profiles.get(user_id, [])
        if not profile:
            continue
        profile_keys = {(entry.tmdb_id, entry.content_type) for entry in profile}
        split = user_splits.get(user_id)
        if split is None:
            raise ValueError(f"missing split for user {user_id}")
        for tmdb_id, content_type in sorted(candidate_keys):
            if (tmdb_id, content_type) in profile_keys:
                raise ValueError(
                    f"seen item leaked into candidates for {user_id}: "
                    f"{tmdb_id}:{content_type}"
                )
            item = catalog_map.get((tmdb_id, content_type))
            if item is None:
                continue
            rows.append(
                FeatureRow(
                    user_id=user_id,
                    tmdb_id=tmdb_id,
                    content_type=content_type,
                    split=split,
                    features=candidate_features(
                        profile,
                        item,
                        vectors[(tmdb_id, content_type)],
                    ),
                    label=int((user_id, tmdb_id, content_type) in positive_keys),
                    profile_size=len(profile),
                )
            )
    return rows


def fit_weight_model(rows: list[FeatureRow]) -> WeightFit:
    """Fit seven action weights and map them to the recommender policy scale."""
    if not rows:
        raise ValueError("cannot fit weights without feature rows")
    matrix = np.asarray([row.features for row in rows], dtype=np.float64)
    labels = np.asarray([row.label for row in rows], dtype=np.int32)
    if len(set(labels.tolist())) < 2:
        raise ValueError("training rows need both positive and negative candidates")

    model = LogisticRegression(C=1.0, max_iter=2000, solver="lbfgs")
    model.fit(matrix, labels)
    coefficients = {
        bucket: float(coefficient)
        for bucket, coefficient in zip(BUCKET_ORDER, model.coef_[0], strict=True)
    }
    scale = max(abs(value) for value in coefficients.values())
    if scale == 0.0:
        raise ValueError("logistic regression produced an all-zero coefficient vector")

    weights = {
        bucket: round(3.0 * value / scale, 6)
        for bucket, value in coefficients.items()
    }
    valid_signs = all(weights[bucket] > 0 for bucket in POSITIVE_BUCKETS) and all(
        weights[bucket] < 0 for bucket in ("rate_low", "dislike")
    )
    return WeightFit(
        coefficients=coefficients,
        weights=weights,
        scale=scale,
        intercept=float(model.intercept_[0]),
        valid_signs=valid_signs,
    )


def _ndcg_at_k(labels: list[int], scores: list[float], k: int) -> float:
    order = np.argsort(np.asarray(scores))[::-1][:k]
    gains = np.asarray([labels[index] for index in order], dtype=np.float64)
    if gains.sum() == 0:
        return 0.0
    discounts = 1.0 / np.log2(np.arange(2, len(gains) + 2))
    dcg = float((gains * discounts).sum())
    ideal = np.ones(min(int(sum(labels)), k), dtype=np.float64)
    ideal_discounts = 1.0 / np.log2(np.arange(2, len(ideal) + 2))
    idcg = float((ideal * ideal_discounts).sum())
    return dcg / idcg if idcg else 0.0


def _recall_at_k(labels: list[int], scores: list[float], k: int) -> float:
    order = np.argsort(np.asarray(scores))[::-1][:k]
    hits = sum(labels[index] for index in order)
    total = sum(labels)
    return hits / total if total else 0.0


def _policy_scores(rows: list[FeatureRow], weights: dict[str, float]) -> list[float]:
    vector = np.asarray(
        [weights.get(bucket, 0.0) if weights.get(bucket, 0.0) > 0 else 0.0 for bucket in BUCKET_ORDER],
        dtype=np.float64,
    )
    matrix = np.asarray([row.features for row in rows], dtype=np.float64)
    return (matrix @ vector).tolist()


def _evaluate_group(
    rows: list[FeatureRow],
    weights: dict[str, float],
    k: int,
) -> dict[str, Any]:
    grouped: dict[str, list[FeatureRow]] = {}
    for row in rows:
        grouped.setdefault(row.user_id, []).append(row)

    recalls: list[float] = []
    ndcgs: list[float] = []
    top_items: set[tuple[int, str]] = set()
    candidates: set[tuple[int, str]] = set()
    users = 0
    for user_rows in grouped.values():
        labels = [row.label for row in user_rows]
        if not any(labels):
            continue
        users += 1
        scores = _policy_scores(user_rows, weights)
        recalls.append(_recall_at_k(labels, scores, k))
        ndcgs.append(_ndcg_at_k(labels, scores, k))
        order = np.argsort(np.asarray(scores))[::-1][:k]
        for index in order:
            top_items.add((user_rows[index].tmdb_id, user_rows[index].content_type))
        for row in user_rows:
            candidates.add((row.tmdb_id, row.content_type))

    return {
        "users": users,
        "candidates": len(rows),
        "recall_at_10": round(float(np.mean(recalls)), 6) if recalls else 0.0,
        "ndcg_at_10": round(float(np.mean(ndcgs)), 6) if ndcgs else 0.0,
        "coverage": round(len(top_items) / len(candidates), 6) if candidates else 0.0,
    }


def evaluate_policy(
    rows: list[FeatureRow],
    weights: dict[str, float],
    k: int = 10,
) -> dict[str, Any]:
    """Evaluate overall, cold-start and warm unseen candidates."""
    overall = _evaluate_group(rows, weights, k)
    cold = _evaluate_group([row for row in rows if row.profile_size <= COLD_START_MAX_PROFILE_ITEMS], weights, k)
    warm = _evaluate_group([row for row in rows if row.profile_size > COLD_START_MAX_PROFILE_ITEMS], weights, k)
    return {**overall, "cold_start": cold, "warm": warm}


def production_weights() -> dict[str, float]:
    """Return the current heuristic weights."""
    return dict(BUCKET_WEIGHTS)


def uniform_weights() -> dict[str, float]:
    """Return equal positive weights for a ranking baseline."""
    return {
        bucket: 1.0 if bucket in POSITIVE_BUCKETS else -1.0
        for bucket in BUCKET_ORDER
    }


def build_recovery_rows(
    hidden_weights: dict[str, float],
    rows: int = 4000,
    seed: int = 42,
) -> list[FeatureRow]:
    """Build a controlled recovery dataset for estimator validation only."""
    rng = np.random.default_rng(seed)
    hidden = np.asarray([hidden_weights[bucket] for bucket in BUCKET_ORDER])
    features = rng.normal(0.0, 1.0, size=(rows, len(BUCKET_ORDER)))
    logits = 1.5 * (features @ hidden) - 0.2
    probabilities = 1.0 / (1.0 + np.exp(-logits))
    targets = rng.binomial(1, probabilities)
    result = []
    for index in range(rows):
        result.append(
            FeatureRow(
                user_id=f"recovery-{index % 50:03d}",
                tmdb_id=index,
                content_type="movie",
                split="train",
                features=tuple(float(value) for value in features[index]),
                label=int(targets[index]),
            )
        )
    return result


def recovery_metrics(fit: WeightFit, hidden_weights: dict[str, float]) -> dict[str, float]:
    """Compare mapped weights against the known hidden weights."""
    hidden = np.asarray([hidden_weights[bucket] for bucket in BUCKET_ORDER])
    learned = np.asarray([fit.weights[bucket] for bucket in BUCKET_ORDER])
    mae = float(np.mean(np.abs(learned - hidden)))
    correlation = float(np.corrcoef(learned, hidden)[0, 1]) if len(hidden) > 1 else 0.0
    return {"mae": round(mae, 6), "rank_correlation": round(correlation, 6)}
