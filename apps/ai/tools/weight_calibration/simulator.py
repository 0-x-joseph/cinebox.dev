"""Synthetic users, exposures, actions and future labels."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

import numpy as np

from app.services.interaction_weights import BUCKET_ORDER, bucket_for
from tools.weight_calibration.buckets import bucket_rank
from tools.weight_calibration.embeddings import center_and_normalize
from tools.weight_calibration.schema import (
    CalibrationEvent,
    CalibrationLabel,
    CatalogItem,
)

# Ground-truth policy used only to generate future labels in the synthetic
# experiment. It deliberately differs from the production heuristic.
HIDDEN_ACTION_WEIGHTS = {
    "view": 0.05,
    "watchlist": 0.10,
    "like": 1.50,
    "rate_high": 3.00,
    "rate_mid": 3.00,
    "rate_low": -0.50,
    "dislike": -2.80,
}


@dataclass(frozen=True, slots=True)
class SimulationConfig:
    users: int = 300
    profile_items: int = 20
    future_candidates: int = 40
    seed: int = 42
    profile_days: int = 180
    future_days: int = 30
    train_ratio: float = 0.70
    validation_ratio: float = 0.15
    anchor_at: datetime = field(
        default_factory=lambda: datetime(2026, 11, 1, 12, 0, tzinfo=timezone.utc)
    )


@dataclass(frozen=True, slots=True)
class SimulationResult:
    events: list[CalibrationEvent]
    labels: list[CalibrationLabel]
    user_splits: dict[str, str]


def _softmax(values: np.ndarray) -> np.ndarray:
    shifted = values - np.max(values)
    exp = np.exp(shifted)
    return exp / exp.sum()


def _split_users(user_ids: list[str], config: SimulationConfig, rng: np.random.Generator) -> dict[str, str]:
    if config.users < 3:
        raise ValueError("at least three users are required")
    order = rng.permutation(len(user_ids))
    train_end = max(1, int(len(user_ids) * config.train_ratio))
    validation_end = max(train_end + 1, int(len(user_ids) * (config.train_ratio + config.validation_ratio)))
    validation_end = min(validation_end, len(user_ids) - 1)
    splits: dict[str, str] = {}
    for position, user_index in enumerate(order):
        if position < train_end:
            split = "train"
        elif position < validation_end:
            split = "validation"
        else:
            split = "test"
        splits[user_ids[int(user_index)]] = split
    return splits


def _event(
    *,
    event_id: str,
    user_id: str,
    item: CatalogItem,
    event_type: str,
    occurred_at: datetime,
    rating_value: float | None = None,
    rank: int | None = None,
) -> CalibrationEvent:
    return CalibrationEvent(
        event_id=event_id,
        user_id=user_id,
        tmdb_id=item.tmdb_id,
        content_type=item.content_type,
        event_type=event_type,
        rating_value=rating_value,
        occurred_at=occurred_at,
        surface="synthetic",
        rank=rank,
        model_version="sim-v1",
        source="synthetic",
    )


def simulate(catalog: list[CatalogItem], config: SimulationConfig) -> SimulationResult:
    """Generate deterministic synthetic profiles, exposures and future positives."""
    if len(catalog) < config.profile_items + config.future_candidates + 1:
        raise ValueError("catalog is too small for the requested simulation")

    rng = np.random.default_rng(config.seed)
    embeddings, _catalog_center = center_and_normalize(
        np.asarray([item.text_embedding for item in catalog], dtype=np.float32)
    )
    popularity = np.asarray([max(item.popularity, 1.0) for item in catalog], dtype=np.float64)
    popularity = np.sqrt(popularity)
    popularity = popularity / popularity.sum()
    user_ids = [f"synthetic-{index:04d}" for index in range(config.users)]
    user_splits = _split_users(user_ids, config, rng)

    events: list[CalibrationEvent] = []
    labels: list[CalibrationLabel] = []
    event_counter = 0
    item_index_by_key = {
        (item.tmdb_id, item.content_type): index
        for index, item in enumerate(catalog)
    }
    for user_index, user_id in enumerate(user_ids):
        profile_start = len(events)
        seed_count = int(rng.integers(3, 10))
        seed_indices = rng.choice(len(catalog), size=seed_count, replace=False, p=popularity)
        centroid = embeddings[seed_indices].mean(axis=0)
        centroid += rng.normal(0.0, 0.04, size=centroid.shape)
        centroid /= max(float(np.linalg.norm(centroid)), 1e-12)
        raw_affinity = embeddings @ centroid
        # Text-embedding similarity has a positive baseline. Center each user's
        # scores so negative actions and low ratings are not structurally absent.
        affinity = (raw_affinity - raw_affinity.mean()) / max(
            float(raw_affinity.std()), 1e-6
        )

        # Profile titles mix latent-preference and broad-popularity exposure so
        # dislikes and low ratings carry genuine negative evidence.
        profile_prob = (
            0.65 * _softmax(affinity.astype(np.float64) * 1.5)
            + 0.35 * popularity
        )
        profile_prob = profile_prob / profile_prob.sum()
        cold_profile_size = max(3, config.profile_items // 4)
        profile_count = cold_profile_size if user_index % 4 == 0 else config.profile_items
        profile_indices = rng.choice(
            len(catalog),
            size=profile_count,
            replace=False,
            p=profile_prob,
        )
        profile_scores = affinity[profile_indices]
        low_cut = float(np.quantile(profile_scores, 1.0 / 3.0))
        high_cut = float(np.quantile(profile_scores, 2.0 / 3.0))

        for item_index in profile_indices:
            item = catalog[int(item_index)]
            score = float(affinity[int(item_index)])
            occurred_at = config.anchor_at - timedelta(
                days=float(rng.uniform(1, config.profile_days)),
                seconds=float(rng.uniform(0, 86400)),
            )
            events.append(
                _event(
                    event_id=f"evt-{event_counter:08d}",
                    user_id=user_id,
                    item=item,
                    event_type="view",
                    occurred_at=occurred_at,
                )
            )
            event_counter += 1

            like_probability = 0.12 + 0.55 * max(0.0, min(1.0, (score + 0.1) / 0.8))
            if rng.random() < like_probability:
                events.append(
                    _event(
                        event_id=f"evt-{event_counter:08d}",
                        user_id=user_id,
                        item=item,
                        event_type="like",
                        occurred_at=occurred_at + timedelta(minutes=1),
                    )
                )
                event_counter += 1

            watchlist_probability = 0.08 + 0.32 * max(
                0.0, min(1.0, (score + 0.20) / 0.80)
            )
            if rng.random() < watchlist_probability:
                events.append(
                    _event(
                        event_id=f"evt-{event_counter:08d}",
                        user_id=user_id,
                        item=item,
                        event_type="watchlist",
                        occurred_at=occurred_at + timedelta(minutes=2),
                    )
                )
                event_counter += 1

            if rng.random() < 0.25:
                if score >= high_cut:
                    rating = float(rng.uniform(7.0, 10.0))
                elif score >= low_cut:
                    rating = float(rng.uniform(5.0, 6.9))
                else:
                    rating = float(rng.uniform(0.0, 4.9))
                events.append(
                    _event(
                        event_id=f"evt-{event_counter:08d}",
                        user_id=user_id,
                        item=item,
                        event_type="rate",
                        rating_value=round(rating, 1),
                        occurred_at=occurred_at + timedelta(minutes=3),
                    )
                )
                event_counter += 1

            if score < low_cut and rng.random() < 0.22:
                events.append(
                    _event(
                        event_id=f"evt-{event_counter:08d}",
                        user_id=user_id,
                        item=item,
                        event_type="dislike",
                        occurred_at=occurred_at + timedelta(minutes=4),
                    )
                )
                event_counter += 1

        # Collapse the profile to the same one-bucket-per-title representation
        # used by the learner, then use the hidden policy to generate future
        # relevance labels from those unseen-candidate features.
        profile_buckets: dict[tuple[int, str], tuple[str, int]] = {}
        for event in events[profile_start:]:
            bucket = bucket_for(event.event_type, event.rating_value)
            if bucket is None:
                continue
            key = (event.tmdb_id, event.content_type)
            current = profile_buckets.get(key)
            if current is None or bucket_rank(bucket) > bucket_rank(current[0]):
                profile_buckets[key] = (bucket, item_index_by_key[key])

        # Future candidates are exposed items that the user has not interacted with.
        future_pool = np.ones(len(catalog), dtype=bool)
        future_pool[list(profile_indices)] = False
        exposure_prob = 0.55 * popularity + 0.45 * _softmax(affinity.astype(np.float64))
        exposure_prob[~future_pool] = 0.0
        exposure_prob /= exposure_prob.sum()
        future_indices = rng.choice(
            len(catalog),
            size=config.future_candidates,
            replace=False,
            p=exposure_prob,
        )
        bucket_sums = {bucket: np.zeros(embeddings.shape[1]) for bucket in BUCKET_ORDER}
        for bucket, item_index in profile_buckets.values():
            bucket_sums[bucket] += embeddings[item_index]
        future_features = np.stack(
            [
                np.asarray(
                    [
                        float(np.dot(embeddings[item_index], bucket_sums[bucket]))
                        for bucket in BUCKET_ORDER
                    ]
                )
                for item_index in future_indices
            ]
        )
        hidden = np.asarray([HIDDEN_ACTION_WEIGHTS[bucket] for bucket in BUCKET_ORDER])
        hidden_score = (future_features @ hidden) / max(1, len(profile_buckets))
        utility = (
            0.05 * affinity[future_indices]
            + 1.50 * hidden_score
            + rng.normal(0.0, 0.020, size=len(future_indices))
        )
        positive_target = max(1, int(round(config.future_candidates * 0.20)))
        positive_positions = set(np.argsort(utility)[-positive_target:].tolist())

        for rank, item_index in enumerate(future_indices, start=1):
            item = catalog[int(item_index)]
            occurred_at = config.anchor_at + timedelta(
                days=float(rng.uniform(1, config.future_days)),
                seconds=float(rng.uniform(0, 86400)),
            )
            events.append(
                _event(
                    event_id=f"evt-{event_counter:08d}",
                    user_id=user_id,
                    item=item,
                    event_type="impression",
                    occurred_at=occurred_at,
                    rank=rank,
                )
            )
            event_counter += 1

            if rank - 1 not in positive_positions:
                continue
            action_roll = rng.random()
            if action_roll < 0.50:
                action = "like"
                rating_value = None
            elif action_roll < 0.80:
                action = "watchlist"
                rating_value = None
            else:
                action = "rate"
                rating_value = round(float(rng.uniform(7.0, 10.0)), 1)
            events.append(
                _event(
                    event_id=f"evt-{event_counter:08d}",
                    user_id=user_id,
                    item=item,
                    event_type=action,
                    rating_value=rating_value,
                    occurred_at=occurred_at + timedelta(minutes=1),
                )
            )
            event_counter += 1
            labels.append(
                CalibrationLabel(
                    user_id=user_id,
                    tmdb_id=item.tmdb_id,
                    content_type=item.content_type,
                    label="future_positive",
                    label_at=occurred_at + timedelta(minutes=1),
                    split=user_splits[user_id],
                )
            )

    return SimulationResult(events=events, labels=labels, user_splits=user_splits)
