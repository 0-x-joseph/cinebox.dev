"""Versioned calibration artifacts and validation."""

from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from app.services.interaction_weights import BUCKET_ORDER
from tools.weight_calibration.schema import iso_utc, utc_now, write_json
from tools.weight_calibration.training import WeightFit

POSITIVE_BUCKETS = {"view", "watchlist", "like", "rate_high", "rate_mid"}
NEGATIVE_BUCKETS = {"rate_low", "dislike"}


@dataclass(frozen=True, slots=True)
class WeightArtifact:
    version: str
    source: str
    generated_at: datetime
    feature_order: tuple[str, ...]
    feature_version: str
    cosine_normalized: bool
    coefficients: dict[str, float]
    weights: dict[str, float]
    scale: float
    intercept: float
    signs_valid: bool
    dataset_manifest: dict[str, Any]
    metrics: dict[str, Any]
    recovery: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        document = asdict(self)
        document["generated_at"] = iso_utc(self.generated_at)
        document["feature_order"] = list(self.feature_order)
        return document


def build_artifact(
    fit: WeightFit,
    *,
    source: str,
    dataset_manifest: dict[str, Any],
    metrics: dict[str, Any],
    recovery: dict[str, Any],
    generated_at: datetime | None = None,
) -> WeightArtifact:
    """Build a calibration artifact from a fitted policy."""
    return WeightArtifact(
        version=f"{source}-v1",
        source=source,
        generated_at=generated_at or utc_now(),
        feature_order=BUCKET_ORDER,
        feature_version="profile_candidate_centered_cosine_v1",
        cosine_normalized=True,
        coefficients=fit.coefficients,
        weights=fit.weights,
        scale=fit.scale,
        intercept=fit.intercept,
        signs_valid=fit.valid_signs,
        dataset_manifest=dataset_manifest,
        metrics=metrics,
        recovery=recovery,
    )


def validate_artifact(document: dict[str, Any]) -> None:
    """Reject malformed or sign-inconsistent calibration artifacts."""
    if document.get("source") not in {"synthetic", "real"}:
        raise ValueError("artifact source must be synthetic or real")
    if tuple(document.get("feature_order", ())) != tuple(BUCKET_ORDER):
        raise ValueError("artifact feature order does not match production buckets")
    weights = document.get("weights")
    if not isinstance(weights, dict) or set(weights) != set(BUCKET_ORDER):
        raise ValueError("artifact weights must contain every production bucket")
    for bucket, value in weights.items():
        if not isinstance(value, (int, float)) or not math.isfinite(float(value)):
            raise ValueError(f"artifact weight for {bucket} is not finite")
    if any(float(weights[bucket]) <= 0 for bucket in POSITIVE_BUCKETS):
        raise ValueError("positive action weights must be positive")
    if any(float(weights[bucket]) >= 0 for bucket in NEGATIVE_BUCKETS):
        raise ValueError("negative action weights must be negative")
    if not document.get("metrics"):
        raise ValueError("artifact must include evaluation metrics")
    if not document.get("dataset_manifest"):
        raise ValueError("artifact must include its dataset manifest")
    if document.get("feature_version") != "profile_candidate_centered_cosine_v1":
        raise ValueError("artifact feature version is missing or unsupported")
    if document.get("cosine_normalized") is not True:
        raise ValueError("artifact must use cosine-normalized features")
    if document.get("signs_valid") is not True:
        raise ValueError("artifact sign validation must pass")


def write_artifact(path: Path, artifact: WeightArtifact) -> None:
    """Validate and write an artifact; invalid artifacts are never written."""
    document = artifact.to_dict()
    validate_artifact(document)
    write_json(path, document)


def load_artifact(path: Path, *, allow_synthetic: bool = False) -> dict[str, Any]:
    """Load an artifact and apply the production synthetic-source guard."""
    document = json.loads(path.read_text(encoding="utf-8"))
    validate_artifact(document)
    if document["source"] == "synthetic" and not allow_synthetic:
        raise ValueError("synthetic calibration artifacts cannot be loaded for production")
    return document
