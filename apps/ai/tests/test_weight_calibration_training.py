from __future__ import annotations

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

if not (Path(__file__).resolve().parents[1] / "tools").is_dir():
    raise unittest.SkipTest("offline calibration tools are not mounted")
if importlib.util.find_spec("sklearn") is None:
    raise unittest.SkipTest("scikit-learn is a dev-only dependency")

from app.services.interaction_weights import BUCKET_ORDER
from tests.test_weight_calibration import fixture_catalog, fixture_config
from tools.weight_calibration.artifact import (
    build_artifact,
    load_artifact,
    validate_artifact,
    write_artifact,
)
from tools.weight_calibration.cli import run_experiment, run_seed_sweep
from tools.weight_calibration.schema import (
    CalibrationEvent,
    CalibrationLabel,
    dataset_hash,
)
from tools.weight_calibration.simulator import (
    HIDDEN_ACTION_WEIGHTS,
    simulate,
)
from tools.weight_calibration.training import (
    FeatureRow,
    build_feature_rows,
    build_recovery_rows,
    evaluate_policy,
    fit_weight_model,
    production_weights,
    recovery_metrics,
    uniform_weights,
    unseen_candidate_rate,
)


class WeightCalibrationTrainingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.catalog = fixture_catalog(600)
        cls.config = fixture_config(
            users=100,
            profile_items=20,
            future_candidates=40,
            seed=42,
        )
        cls.result = simulate(cls.catalog, cls.config)
        cls.rows = build_feature_rows(
            cls.result.events,
            cls.result.labels,
            cls.catalog,
            cls.result.user_splits,
            cls.config.anchor_at,
        )
        cls.train_rows = [row for row in cls.rows if row.split == "train"]
        cls.test_rows = [row for row in cls.rows if row.split == "test"]
        cls.fit = fit_weight_model(cls.train_rows)

    def test_candidates_are_all_unseen(self) -> None:
        self.assertEqual(
            unseen_candidate_rate(
                self.result.events,
                self.catalog,
                self.config.anchor_at,
                self.result.labels,
            ),
            1.0,
        )

    def test_dataset_hash_is_deterministic(self) -> None:
        rerun = simulate(self.catalog, self.config)
        self.assertEqual(
            dataset_hash(self.result.events, self.result.labels, self.catalog),
            dataset_hash(rerun.events, rerun.labels, self.catalog),
        )

    def test_seen_item_in_positive_labels_is_rejected(self) -> None:
        profile_event = next(
            event
            for event in self.result.events
            if event.event_type != "impression"
            and event.occurred_at <= self.config.anchor_at
        )
        leaked_label = CalibrationLabel(
            user_id=profile_event.user_id,
            tmdb_id=profile_event.tmdb_id,
            content_type=profile_event.content_type,
            label="future_positive",
            label_at=self.config.anchor_at.replace(day=2),
            split=self.result.user_splits[profile_event.user_id],
        )
        with self.assertRaisesRegex(ValueError, "seen item leaked"):
            build_feature_rows(
                self.result.events,
                [*self.result.labels, leaked_label],
                self.catalog,
                self.result.user_splits,
                self.config.anchor_at,
            )

    def test_seen_item_in_candidate_set_is_rejected(self) -> None:
        profile_event = next(
            event
            for event in self.result.events
            if event.event_type != "impression"
            and event.occurred_at <= self.config.anchor_at
        )
        leaked = CalibrationEvent(
            event_id="leak-1",
            user_id=profile_event.user_id,
            tmdb_id=profile_event.tmdb_id,
            content_type=profile_event.content_type,
            event_type="impression",
            rating_value=None,
            occurred_at=self.config.anchor_at.replace(day=2),
            surface="synthetic",
            rank=1,
            model_version="sim-v1",
            source="synthetic",
        )
        with self.assertRaisesRegex(ValueError, "seen item leaked"):
            build_feature_rows(
                [*self.result.events, leaked],
                self.result.labels,
                self.catalog,
                self.result.user_splits,
                self.config.anchor_at,
            )

    def test_cold_start_slice_is_reported(self) -> None:
        self.assertTrue(any(row.profile_size <= 5 for row in self.test_rows))
        self.assertTrue(any(row.profile_size > 5 for row in self.test_rows))
        metrics = evaluate_policy(self.test_rows, self.fit.weights)
        self.assertGreater(metrics["cold_start"]["users"], 0)
        self.assertGreater(metrics["warm"]["users"], 0)

    def test_fit_recovers_signs_and_policy_scale(self) -> None:
        self.assertTrue(self.fit.valid_signs)
        self.assertEqual(set(self.fit.weights), set(BUCKET_ORDER))
        self.assertAlmostEqual(max(abs(value) for value in self.fit.weights.values()), 3.0)
        self.assertTrue(
            all(self.fit.weights[bucket] > 0 for bucket in BUCKET_ORDER if bucket not in {"rate_low", "dislike"})
        )
        for bucket in ("rate_low", "dislike"):
            self.assertLess(self.fit.weights[bucket], 0)

    def test_fit_approximates_hidden_policy(self) -> None:
        recovery = recovery_metrics(self.fit, HIDDEN_ACTION_WEIGHTS)
        self.assertLess(recovery["mae"], 0.75)
        self.assertGreater(recovery["rank_correlation"], 0.85)

    def test_ranking_metrics_reward_correct_order(self) -> None:
        rows = [
            FeatureRow("u-1", 1, "movie", "test", (1.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0), 1),
            FeatureRow("u-1", 2, "movie", "test", (0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0), 0),
        ]
        metrics = evaluate_policy(rows, production_weights(), k=1)
        self.assertEqual(metrics["recall_at_10"], 1.0)
        self.assertEqual(metrics["ndcg_at_10"], 1.0)
        self.assertEqual(metrics["users"], 1)

    def test_learned_policy_beats_production_on_test_users(self) -> None:
        production = evaluate_policy(self.test_rows, production_weights())
        learned = evaluate_policy(self.test_rows, self.fit.weights)
        uniform = evaluate_policy(self.test_rows, uniform_weights())
        self.assertGreater(learned["recall_at_10"], production["recall_at_10"])
        self.assertGreater(learned["ndcg_at_10"], production["ndcg_at_10"])
        self.assertGreater(learned["recall_at_10"], uniform["recall_at_10"])

    def test_recovery_check_uses_controlled_data(self) -> None:
        recovery_rows = build_recovery_rows(HIDDEN_ACTION_WEIGHTS, seed=42)
        recovery_fit = fit_weight_model(recovery_rows)
        metrics = recovery_metrics(recovery_fit, HIDDEN_ACTION_WEIGHTS)
        self.assertLess(metrics["mae"], 0.5)
        self.assertGreater(metrics["rank_correlation"], 0.9)

    def test_artifact_validation_rejects_bad_weights(self) -> None:
        artifact = build_artifact(
            self.fit,
            source="synthetic",
            dataset_manifest={"source": "synthetic"},
            metrics={"test": {}},
            recovery={},
        )
        document = artifact.to_dict()
        validate_artifact(document)
        invalid = json.loads(json.dumps(document))
        invalid["weights"]["like"] = -1.0
        with self.assertRaisesRegex(ValueError, "positive action weights"):
            validate_artifact(invalid)
        invalid = json.loads(json.dumps(document))
        invalid["feature_order"] = ["view"]
        with self.assertRaisesRegex(ValueError, "feature order"):
            validate_artifact(invalid)

    def test_synthetic_artifact_is_rejected_by_production_loader(self) -> None:
        artifact = build_artifact(
            self.fit,
            source="synthetic",
            dataset_manifest={"source": "synthetic"},
            metrics={"test": {"recall_at_10": 0.5}},
            recovery={},
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "weights.json"
            write_artifact(path, artifact)
            with self.assertRaisesRegex(ValueError, "synthetic calibration artifacts"):
                load_artifact(path)
            loaded = load_artifact(path, allow_synthetic=True)
        self.assertEqual(loaded["source"], "synthetic")

    def test_artifact_writer_is_atomic_and_validates(self) -> None:
        artifact = build_artifact(
            self.fit,
            source="synthetic",
            dataset_manifest={"source": "synthetic"},
            metrics={"test": {"recall_at_10": 0.5}},
            recovery={},
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "weights.json"
            write_artifact(path, artifact)
            written = json.loads(path.read_text())
        self.assertEqual(written["feature_order"], list(BUCKET_ORDER))
        self.assertEqual(written["feature_version"], "profile_candidate_centered_cosine_v1")
        self.assertNotIn("weights.json.tmp", str(path))

    def test_seed_sweep_reports_aggregates_and_cold_start(self) -> None:
        sweep = run_seed_sweep(
            catalog=self.catalog,
            base_config=self.config,
            seeds=[42, 43],
        )
        self.assertEqual(sweep["count"], 2)
        self.assertIn("cold_start_recall_at_10", sweep["aggregate"]["learned"])
        self.assertGreaterEqual(
            sweep["aggregate"]["learned"]["recall_at_10"]["ci95"],
            0.0,
        )

    def test_end_to_end_run_writes_dataset_and_artifact(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            summary = run_experiment(
                catalog=self.catalog,
                simulation_config=self.config,
                output_dir=Path(tmp),
            )
            artifact_path = Path(summary["artifact_path"])
            dataset_dir = Path(summary["dataset_dir"])
            self.assertTrue(artifact_path.is_file())
            self.assertTrue((dataset_dir / "events.jsonl.gz").is_file())
            self.assertTrue((dataset_dir / "labels.jsonl.gz").is_file())
            self.assertTrue((dataset_dir / "catalog_sample.jsonl.gz").is_file())
            self.assertTrue((dataset_dir / "manifest.json").is_file())
            validate_artifact(json.loads(artifact_path.read_text()))
        self.assertEqual(summary["unseen_candidate_rate"], 1.0)
        self.assertEqual(summary["signs_valid"], True)
        self.assertGreater(
            summary["test"]["learned"]["recall_at_10"],
            summary["test"]["production"]["recall_at_10"],
        )


if __name__ == "__main__":
    unittest.main()
