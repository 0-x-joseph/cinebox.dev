"""Run the synthetic interaction-weight calibration experiment."""

from __future__ import annotations

import argparse
import json
import statistics
from dataclasses import asdict, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.services.interaction_weights import BUCKET_ORDER
from tools.weight_calibration.artifact import build_artifact, write_artifact
from tools.weight_calibration.catalog import (
    catalog_snapshot_hash,
    load_catalog_sample,
)
from tools.weight_calibration.schema import (
    build_manifest,
    dataset_hash,
    utc_now,
    write_json,
    write_jsonl_gz,
)
from tools.weight_calibration.simulator import (
    HIDDEN_ACTION_WEIGHTS,
    SimulationConfig,
    simulate,
)
from tools.weight_calibration.training import (
    build_feature_rows,
    build_recovery_rows,
    evaluate_policy,
    fit_weight_model,
    production_weights,
    recovery_metrics,
    uniform_weights,
    unseen_candidate_rate,
)


def _rows_for_split(rows, split):
    return [row for row in rows if row.split == split]


def evaluate_seed(
    *,
    catalog,
    simulation_config: SimulationConfig,
) -> dict[str, Any]:
    """Generate one seed and evaluate all policies without writing artifacts."""
    result = simulate(catalog, simulation_config)
    candidate_unseen_rate = unseen_candidate_rate(
        result.events,
        catalog,
        simulation_config.anchor_at,
        result.labels,
    )
    if candidate_unseen_rate != 1.0:
        raise ValueError("seen profile items leaked into the candidate set")

    rows = build_feature_rows(
        result.events,
        result.labels,
        catalog,
        result.user_splits,
        simulation_config.anchor_at,
    )
    train_rows = _rows_for_split(rows, "train")
    validation_rows = _rows_for_split(rows, "validation")
    test_rows = _rows_for_split(rows, "test")
    if not train_rows:
        raise ValueError("simulation produced no training rows")
    if not test_rows:
        raise ValueError("simulation produced no test rows")

    fit = fit_weight_model(train_rows)
    if not fit.valid_signs:
        raise ValueError("recovered weights violate action signs")

    production = evaluate_policy(test_rows, production_weights())
    learned = evaluate_policy(test_rows, fit.weights)
    uniform = evaluate_policy(test_rows, uniform_weights())

    recovery_rows = build_recovery_rows(
        HIDDEN_ACTION_WEIGHTS,
        seed=simulation_config.seed,
    )
    recovery_fit = fit_weight_model(recovery_rows)
    recovery = recovery_metrics(recovery_fit, HIDDEN_ACTION_WEIGHTS)

    return {
        "result": result,
        "rows": rows,
        "train_rows": train_rows,
        "validation_rows": validation_rows,
        "test_rows": test_rows,
        "fit": fit,
        "unseen_candidate_rate": candidate_unseen_rate,
        "recovery": recovery,
        "test": {
            "production": production,
            "learned": learned,
            "uniform": uniform,
        },
    }


def run_experiment(
    *,
    catalog,
    simulation_config: SimulationConfig,
    output_dir: Path,
) -> dict[str, Any]:
    """Generate a dataset, fit weights and evaluate unseen-item ranking."""
    evaluation = evaluate_seed(
        catalog=catalog,
        simulation_config=simulation_config,
    )
    result = evaluation["result"]
    fit = evaluation["fit"]
    recovery = evaluation["recovery"]
    data_hash = dataset_hash(result.events, result.labels, catalog)
    manifest = build_manifest(
        source="synthetic",
        seed=simulation_config.seed,
        generated_at=utc_now(),
        cutoff_at=simulation_config.anchor_at,
        catalog_snapshot_hash=catalog_snapshot_hash(catalog),
        dataset_hash=data_hash,
        generation_config={
            **asdict(simulation_config),
            "anchor_at": simulation_config.anchor_at.isoformat(),
            "feature_order": list(BUCKET_ORDER),
            "recovery_hidden_weights": HIDDEN_ACTION_WEIGHTS,
        },
    )

    dataset_dir = output_dir / "synthetic" / "v1"
    write_jsonl_gz(
        dataset_dir / "events.jsonl.gz",
        [event.to_dict() for event in result.events],
    )
    write_jsonl_gz(
        dataset_dir / "labels.jsonl.gz",
        [label.to_dict() for label in result.labels],
    )
    write_jsonl_gz(
        dataset_dir / "catalog_sample.jsonl.gz",
        [item.to_dict() for item in catalog],
    )
    write_json(dataset_dir / "manifest.json", manifest)

    validation_rows = evaluation["validation_rows"]
    artifact = build_artifact(
        fit,
        source="synthetic",
        dataset_manifest=manifest,
        metrics={
            "unseen_candidate_rate": evaluation["unseen_candidate_rate"],
            "validation": (
                evaluate_policy(validation_rows, fit.weights)
                if validation_rows
                else {}
            ),
            "test": evaluation["test"],
            "recovery": recovery,
        },
        recovery=recovery,
    )
    artifact_path = output_dir / "artifacts" / "synthetic_weights_v1.json"
    write_artifact(artifact_path, artifact)

    return {
        "events": len(result.events),
        "labels": len(result.labels),
        "dataset_hash": data_hash,
        "unseen_candidate_rate": evaluation["unseen_candidate_rate"],
        "rows": len(evaluation["rows"]),
        "train_rows": len(evaluation["train_rows"]),
        "validation_rows": len(validation_rows),
        "test_rows": len(evaluation["test_rows"]),
        "coefficients": fit.coefficients,
        "weights": fit.weights,
        "signs_valid": fit.valid_signs,
        "recovery": recovery,
        "test": evaluation["test"],
        "dataset_dir": str(dataset_dir),
        "artifact_path": str(artifact_path),
    }


def _interval(values: list[float]) -> dict[str, float]:
    mean = statistics.mean(values)
    if len(values) < 2:
        return {"mean": round(mean, 6), "ci95": 0.0}
    deviation = statistics.stdev(values)
    return {
        "mean": round(mean, 6),
        "ci95": round(1.96 * deviation / (len(values) ** 0.5), 6),
    }


def run_seed_sweep(
    *,
    catalog,
    base_config: SimulationConfig,
    seeds: list[int],
) -> dict[str, Any]:
    """Run the unseen-item comparison repeatedly and report mean/CI."""
    if not seeds:
        raise ValueError("at least one seed is required")
    per_seed: list[dict[str, Any]] = []
    for seed in seeds:
        evaluation = evaluate_seed(
            catalog=catalog,
            simulation_config=replace(base_config, seed=seed),
        )
        per_seed.append(
            {
                "seed": seed,
                "weights": evaluation["fit"].weights,
                "test": evaluation["test"],
                "unseen_candidate_rate": evaluation["unseen_candidate_rate"],
            }
        )

    policies = ("production", "learned", "uniform")
    metrics = ("recall_at_10", "ndcg_at_10", "coverage")
    aggregate = {
        policy: {
            metric: _interval(
                [entry["test"][policy][metric] for entry in per_seed]
            )
            for metric in metrics
        }
        for policy in policies
    }
    for policy in policies:
        aggregate[policy]["cold_start_recall_at_10"] = _interval(
            [
                entry["test"][policy]["cold_start"]["recall_at_10"]
                for entry in per_seed
            ]
        )
        aggregate[policy]["cold_start_ndcg_at_10"] = _interval(
            [
                entry["test"][policy]["cold_start"]["ndcg_at_10"]
                for entry in per_seed
            ]
        )
    learned_wins = {
        "recall_at_10": sum(
            entry["test"]["learned"]["recall_at_10"]
            > entry["test"]["production"]["recall_at_10"]
            for entry in per_seed
        ),
        "ndcg_at_10": sum(
            entry["test"]["learned"]["ndcg_at_10"]
            > entry["test"]["production"]["ndcg_at_10"]
            for entry in per_seed
        ),
        "cold_start_recall_at_10": sum(
            entry["test"]["learned"]["cold_start"]["recall_at_10"]
            > entry["test"]["production"]["cold_start"]["recall_at_10"]
            for entry in per_seed
        ),
        "cold_start_ndcg_at_10": sum(
            entry["test"]["learned"]["cold_start"]["ndcg_at_10"]
            > entry["test"]["production"]["cold_start"]["ndcg_at_10"]
            for entry in per_seed
        ),
    }
    return {
        "seeds": seeds,
        "count": len(seeds),
        "aggregate": aggregate,
        "learned_wins_over_production": learned_wins,
        "per_seed": per_seed,
    }


def parse_args() -> argparse.Namespace:
    """Parse calibration CLI options."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog-limit", type=int, default=3000)
    parser.add_argument("--users", type=int, default=300)
    parser.add_argument("--profile-items", type=int, default=20)
    parser.add_argument("--future-candidates", type=int, default=40)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument(
        "--seeds",
        type=str,
        default=None,
        help="Comma-separated seeds for a sweep; omit to write one artifact",
    )
    parser.add_argument("--output-dir", type=Path, default=Path("data/weight_calibration"))
    parser.add_argument("--database-url", type=str, default=None)
    parser.add_argument(
        "--anchor-at",
        type=str,
        default="2026-11-01T12:00:00Z",
        help="ISO timestamp used as the synthetic profile/future cutoff",
    )
    return parser.parse_args()


def main() -> int:
    """Run the calibration CLI."""
    args = parse_args()
    anchor = datetime.fromisoformat(args.anchor_at.replace("Z", "+00:00"))
    if anchor.tzinfo is None:
        anchor = anchor.replace(tzinfo=timezone.utc)
    catalog = load_catalog_sample(
        limit=args.catalog_limit,
        seed=args.seed,
        database_url=args.database_url,
    )
    if not catalog:
        raise SystemExit("catalog sample is empty")
    config = SimulationConfig(
        users=args.users,
        profile_items=args.profile_items,
        future_candidates=args.future_candidates,
        seed=args.seed,
        anchor_at=anchor,
    )
    if args.seeds:
        seeds = [int(value.strip()) for value in args.seeds.split(",") if value.strip()]
        summary = run_seed_sweep(
            catalog=catalog,
            base_config=config,
            seeds=seeds,
        )
    else:
        summary = run_experiment(
            catalog=catalog,
            simulation_config=config,
            output_dir=args.output_dir,
        )
    print(json.dumps(summary, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
