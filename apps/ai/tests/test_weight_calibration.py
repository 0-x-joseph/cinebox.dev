from __future__ import annotations

import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

if not (Path(__file__).resolve().parents[1] / "tools").is_dir():
    raise unittest.SkipTest("offline calibration tools are not mounted")

import numpy as np

from tools.weight_calibration.schema import (
    CalibrationEvent,
    CalibrationLabel,
    CatalogItem,
    build_manifest,
    read_jsonl_gz,
    write_jsonl_gz,
)
from tools.weight_calibration.simulator import SimulationConfig, simulate


def fixture_catalog(size: int = 60, dimensions: int = 8) -> list[CatalogItem]:
    rng = np.random.default_rng(123)
    items = []
    for index in range(size):
        items.append(
            CatalogItem(
                tmdb_id=1000 + index,
                content_type="movie" if index % 2 == 0 else "tv",
                title=f"Fixture {index}",
                text_embedding=rng.normal(size=dimensions).astype(float).tolist(),
                release_date=f"{2000 + index % 20}-01-01",
                genres=[index % 4],
                popularity=float(index + 1),
            )
        )
    return items


def fixture_config(**overrides) -> SimulationConfig:
    values = {
        "users": 12,
        "profile_items": 8,
        "future_candidates": 10,
        "seed": 7,
        "anchor_at": datetime(2026, 11, 1, 12, 0, tzinfo=timezone.utc),
    }
    values.update(overrides)
    return SimulationConfig(**values)


class CalibrationSchemaTests(unittest.TestCase):
    def test_jsonl_round_trip(self) -> None:
        event = CalibrationEvent(
            event_id="e-1",
            user_id="u-1",
            tmdb_id=1000,
            content_type="movie",
            event_type="view",
            rating_value=None,
            occurred_at=datetime(2026, 11, 1, tzinfo=timezone.utc),
            surface="synthetic",
            rank=None,
            model_version="sim-v1",
            source="synthetic",
        )
        label = CalibrationLabel(
            user_id="u-1",
            tmdb_id=1001,
            content_type="tv",
            label="future_positive",
            label_at=datetime(2026, 11, 2, tzinfo=timezone.utc),
            split="train",
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "events.jsonl.gz"
            write_jsonl_gz(path, [event.to_dict(), label.to_dict()])
            rows = read_jsonl_gz(path)
        self.assertEqual(rows[0]["event_id"], "e-1")
        self.assertEqual(rows[0]["occurred_at"], "2026-11-01T00:00:00Z")
        self.assertEqual(rows[1]["label"], "future_positive")

    def test_committed_fixture_is_loadable(self) -> None:
        path = (
            Path(__file__).parent
            / "fixtures"
            / "weight_calibration"
            / "catalog_sample.jsonl.gz"
        )
        rows = read_jsonl_gz(path)
        self.assertEqual(len(rows), 120)
        item = CatalogItem(**rows[0])
        self.assertEqual(len(item.text_embedding), 16)
        self.assertIn(item.content_type, {"movie", "tv"})

    def test_manifest_has_contract_fields(self) -> None:
        manifest = build_manifest(
            source="synthetic",
            seed=42,
            generated_at=datetime(2026, 11, 1, tzinfo=timezone.utc),
            cutoff_at=datetime(2026, 11, 1, tzinfo=timezone.utc),
            catalog_snapshot_hash="abc",
            dataset_hash="def",
        )
        self.assertEqual(manifest["source"], "synthetic")
        self.assertEqual(manifest["schema_version"], "1.0")
        self.assertEqual(manifest["catalog_snapshot_hash"], "abc")
        self.assertEqual(manifest["dataset_hash"], "def")


class SimulatorTests(unittest.TestCase):
    def test_simulation_is_deterministic(self) -> None:
        catalog = fixture_catalog()
        config = fixture_config()
        first = simulate(catalog, config)
        second = simulate(catalog, config)
        self.assertEqual(
            [event.to_dict() for event in first.events],
            [event.to_dict() for event in second.events],
        )
        self.assertEqual(
            [label.to_dict() for label in first.labels],
            [label.to_dict() for label in second.labels],
        )
        self.assertEqual(first.user_splits, second.user_splits)

    def test_future_candidates_are_unseen_and_labels_are_unseen(self) -> None:
        catalog = fixture_catalog()
        config = fixture_config()
        result = simulate(catalog, config)
        profile_keys: dict[str, set[tuple[int, str]]] = {}
        for event in result.events:
            if event.event_type != "impression" and event.occurred_at <= config.anchor_at:
                profile_keys.setdefault(event.user_id, set()).add(
                    (event.tmdb_id, event.content_type)
                )

        candidate_keys = {
            (event.user_id, event.tmdb_id, event.content_type)
            for event in result.events
            if event.event_type == "impression"
        }
        for user_id, tmdb_id, content_type in candidate_keys:
            self.assertNotIn(
                (tmdb_id, content_type),
                profile_keys.get(user_id, set()),
                "candidate item must not be in the user's profile",
            )

        for label in result.labels:
            self.assertNotIn(
                (label.tmdb_id, label.content_type),
                profile_keys.get(label.user_id, set()),
                "future-positive label must not be a profile item",
            )

    def test_all_users_have_a_split_and_labels(self) -> None:
        result = simulate(fixture_catalog(), fixture_config())
        self.assertEqual(set(result.user_splits.values()), {"train", "validation", "test"})
        labelled_users = {label.user_id for label in result.labels}
        self.assertEqual(labelled_users, set(result.user_splits))


if __name__ == "__main__":
    unittest.main()
