# Interaction-weight calibration

Offline experiment for validating the seven interaction action weights with synthetic users.
The production policy remains the heuristic in `app/services/interaction_weights.py`; nothing in
this directory is imported by the FastAPI service or copied into the production image.

## What the experiment tests

1. **Unseen-item ranking** — every future candidate is absent from the user's profile history.
   The run fails if a profile title reaches a candidate or a positive label.
2. **Coefficient recovery** — a known hidden seven-bucket policy generates future labels. The
   learned mapped weights are compared with that hidden policy.
3. **Policy comparison** — production, learned and uniform weights are scored on the same
   held-out candidates with `Recall@10`, `NDCG@10` and coverage. A cold-start slice (users with
   five or fewer profile actions) is reported alongside warm users.
4. **Determinism** — fixed seeds produce the same dataset hash and metrics. The manifest records
   the seed, cutoff, catalog hash, dataset hash, embedding metadata and generation config.

The hidden policy is synthetic and deliberately differs from the production vector. These numbers
validate the method; they do not prove that any weight vector is optimal for real users.

## Data contract

The trainer reads only these canonical files. A future real-data extractor must emit the same
schema, with `source: "real"` and true event timestamps.

```text
data/weight_calibration/
├── synthetic/
│   └── v1/
│       ├── manifest.json
│       ├── events.jsonl.gz
│       ├── labels.jsonl.gz
│       └── catalog_sample.jsonl.gz
└── artifacts/
    └── synthetic_weights_v1.json
```

`events` columns: `event_id`, `user_id`, `tmdb_id`, `content_type`, `event_type`,
`rating_value`, `occurred_at`, `surface`, `rank`, `model_version`, `source`.

`labels` columns: `user_id`, `tmdb_id`, `content_type`, `label`, `label_at`, `split`.

`catalog_sample` columns: `tmdb_id`, `content_type`, `title`, `text_embedding`,
`release_date`, `genres`, `popularity`.

The generated directory is Git-ignored. The committed reproducibility inputs are the generator,
schema, fixed seeds and the tiny fixture in `tests/fixtures/weight_calibration/`.

## Method

For each user `u` and unseen candidate `j`:

```text
f[u,j,b] = sum(cos(e_i, e_j) for profile items i in bucket b)
```

The seven buckets are `view`, `watchlist`, `like`, `rate_high`, `rate_mid`, `rate_low` and
`dislike`. Profile titles are collapsed to the strongest bucket per title, with explicit feedback
winning a tie against a view.

Catalog embeddings are mean-centered and then length-normalized before cosine comparisons. Text
embeddings have a strong positive anisotropy baseline; without centering, every bucket sum looks
positive and low ratings/dislikes carry no usable negative signal. The simulator and trainer use
the same centered representation, and the artifact records
`feature_version: "profile_candidate_centered_cosine_v1"`.

Fit L2-regularized logistic regression on training users:

```text
P(future_positive) = sigmoid(alpha + sum(beta_b * f[u,j,b]))
```

Map coefficients to the production scale:

```text
m = max(abs(beta_b))
w_b = 3.0 * beta_b / m
```

Positive buckets must have positive weights and `rate_low` / `dislike` must be negative. If the
signs fail, the artifact is rejected rather than clipped. Ranking uses positive buckets only,
matching the current centroid recommender; negative weights are retained for auditability and
future negative-repulsion work.

## Running

From `apps/ai`, with the AI database running and the catalog embedded:

```bash
PYTHONPATH=. .venv/bin/python -m tools.weight_calibration.cli \
  --catalog-limit 3000 \
  --users 300 \
  --future-candidates 40 \
  --seed 42 \
  --output-dir data/weight_calibration
```

The CLI is read-only against the catalog and writes only under the output directory. It prints
the dataset hash, learned weights, recovery metrics and the tested ranking comparison.

Repeated-seed sweep (mean and 95% confidence interval; no dataset is written for the sweep):

```bash
PYTHONPATH=. .venv/bin/python -m tools.weight_calibration.cli \
  --catalog-limit 3000 \
  --users 300 \
  --seeds 42,43,44,45,46
```

The optional Make target wraps the single-seed command:

```bash
make weights-calibrate
```

The notebook `notebooks/11_weight_recovery.ipynb` is a thin report over the same package and uses
the committed fixture, so it can execute without a database.

## Tests

```bash
PYTHONPATH=. .venv/bin/python -m unittest \
  tests.test_interaction_weights \
  tests.test_weight_calibration \
  tests.test_weight_calibration_training
```

Coverage includes bucket parity, deterministic generation, unseen-candidate and unseen-label
assertions, coefficient mapping, sign rejection, ranking metrics, artifact validation and an
end-to-end CLI run.

`scikit-learn` is a dev-only dependency. The calibration test modules skip when the offline
`tools/` package or dev extras are unavailable (for example in the production Docker test image);
run `make setup-dev` and `make test-local` for the full suite.

## Future integration

The intended future path is an explicit `WeightPolicy` loader that:

- defaults to the current heuristic;
- accepts only validated artifacts with `source: "real"` for production;
- never silently loads a synthetic artifact;
- logs the policy version.

No loader is wired into the recommender on this branch. Real chronological calibration still
requires recommendation exposure logging and a true `occurred_at` timestamp; until both exist,
the real-data extractor is intentionally not implemented.
