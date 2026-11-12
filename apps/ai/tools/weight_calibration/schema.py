"""Canonical dataset rows and JSONL artifact helpers."""

from __future__ import annotations

import gzip
import hashlib
import json
import os
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

SCHEMA_VERSION = "1.0"
SURFACES = {"for-you", "description", "cast", "covers", "synthetic"}
EVENT_TYPES = {
    "impression",
    "view",
    "like",
    "dislike",
    "watchlist",
    "rate",
}


def utc_now() -> datetime:
    """Return the current UTC datetime with a timezone."""
    return datetime.now(timezone.utc)


def iso_utc(value: datetime) -> str:
    """Serialize a datetime as ISO-8601 UTC with a Z suffix."""
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


@dataclass(frozen=True, slots=True)
class CalibrationEvent:
    event_id: str
    user_id: str
    tmdb_id: int
    content_type: str
    event_type: str
    rating_value: float | None
    occurred_at: datetime
    surface: str
    rank: int | None
    model_version: str | None
    source: str

    def to_dict(self) -> dict[str, Any]:
        out = asdict(self)
        out["occurred_at"] = iso_utc(self.occurred_at)
        return out


@dataclass(frozen=True, slots=True)
class CalibrationLabel:
    user_id: str
    tmdb_id: int
    content_type: str
    label: str
    label_at: datetime
    split: str

    def to_dict(self) -> dict[str, Any]:
        out = asdict(self)
        out["label_at"] = iso_utc(self.label_at)
        return out


@dataclass(frozen=True, slots=True)
class CatalogItem:
    tmdb_id: int
    content_type: str
    title: str
    text_embedding: list[float]
    release_date: str | None
    genres: list[int]
    popularity: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def write_jsonl_gz(path: Path, rows: Iterable[dict[str, Any]]) -> None:
    """Write JSONL rows atomically through gzip."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp")
    with gzip.open(temporary, "wt", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, separators=(",", ":"), sort_keys=True))
            handle.write("\n")
    os.replace(temporary, path)


def read_jsonl_gz(path: Path) -> list[dict[str, Any]]:
    """Read a gzipped JSONL file."""
    with gzip.open(path, "rt", encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def write_json(path: Path, document: dict[str, Any]) -> None:
    """Write a JSON document atomically."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp")
    temporary.write_text(
        json.dumps(document, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, path)


def build_manifest(
    *,
    source: str,
    seed: int,
    generated_at: datetime,
    cutoff_at: datetime,
    catalog_snapshot_hash: str,
    dataset_hash: str | None = None,
    embedding_model: str = "all-MiniLM-L6-v2",
    embedding_version: int = 2,
    generation_config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build the dataset manifest shared by synthetic and real extracts."""
    return {
        "dataset_version": f"{source}-v1",
        "source": source,
        "seed": seed,
        "generated_at": iso_utc(generated_at),
        "cutoff_at": iso_utc(cutoff_at),
        "catalog_snapshot_hash": catalog_snapshot_hash,
        "dataset_hash": dataset_hash,
        "embedding_model": embedding_model,
        "embedding_version": embedding_version,
        "schema_version": SCHEMA_VERSION,
        "generation_config": generation_config or {},
    }


def dataset_hash(
    events: Iterable[CalibrationEvent],
    labels: Iterable[CalibrationLabel],
    catalog: Iterable[CatalogItem],
) -> str:
    """Hash canonical rows, excluding non-deterministic run metadata."""
    digest = hashlib.sha256()
    for row in catalog:
        digest.update(json.dumps(row.to_dict(), sort_keys=True, separators=(",", ":")).encode())
        digest.update(b"\n")
    for row in events:
        digest.update(json.dumps(row.to_dict(), sort_keys=True, separators=(",", ":")).encode())
        digest.update(b"\n")
    for row in labels:
        digest.update(json.dumps(row.to_dict(), sort_keys=True, separators=(",", ":")).encode())
        digest.update(b"\n")
    return digest.hexdigest()
