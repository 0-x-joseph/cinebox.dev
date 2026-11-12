# AI Service — Exploration & Analysis Notebooks

This directory contains Jupyter notebooks used during the development of the CineBox AI service. 

Rather than relying on rules of thumb or untested assumptions, we use these notebooks to:
1. **Audit and sanity-check data**: verify catalog distributions, metadata completeness, and recommendation quality against real titles.
2. **Benchmark performance before building**: time model inference on real CPU hardware and measure database query latency so we know what can run synchronously vs. what needs a background worker.
3. **Calibrate thresholds**: observe actual cosine-similarity score distributions across our embeddings instead of guessing arbitrary cutoff numbers.
4. **Prototype queries**: test SQL aggregations for analytics endpoints on real tables before writing FastAPI route code.

These notebooks are committed with their outputs so anyone reviewing or evaluating the project can see the data behind our technical choices.

---

## Quickstart

Notebook dependencies (`jupyter`, `pandas`, `matplotlib`, etc.) are separated under the `dev` dependency group in `pyproject.toml` so they are never installed in production Docker containers.

To run or edit these notebooks locally:

```bash
# From apps/ai directory
.venv/bin/pip install -e ".[dev]"
.venv/bin/jupyter lab  # or jupyter notebook
```

Make sure your local Postgres/pgvector container is running (`docker compose up -d`).

---

## Notebook Index

| Notebook | Focus | Key Takeaway |
| :--- | :--- | :--- |
| **`01_catalog_distribution_analysis.ipynb`** | Catalog audit | Breakdown of 6,283 items across movies vs TV, genres, release years, and field completeness (>94% overview coverage, 100% embeddings). |
| **`02_embedding_quality_check.ipynb`** | Recommendation sanity check | Tests 8 anchor titles (*Inception*, *The Godfather*, *Parasite*, etc.) across text similarity and cast graphs to verify recommendations are coherent. |
| **`03_jit_fallback_similarity_threshold.ipynb`** | Latency profiling & JIT threshold | Measures CPU text embedding (~30ms) vs CLIP (~118ms+), and establishes an empirical 0.45 similarity cutoff for un-ingested TMDB titles. |
| **`04_analytics_query_prototyping.ipynb`** | User profile analytics | Prototypes and benchmarks SQL queries for user genre affinity, rating histograms, and taste archetypes (<1ms latency). |
| **`05_lexical_bias_mitigation.ipynb`** | Dense embedding lexical bias | Diagnoses title-token dominance in bi-encoders, demonstrates failure of simple thresholding, and validates overview-first query embedding and overview length floors. |
| **`06_user_taste_analytics_dashboard.ipynb`** | User taste profile dashboard | Visual 6-panel verification of multi-dimensional user taste analytics, critic divergence vs TMDB consensus, and sub-5ms aggregation performance across contrasting user archetypes. |
| **`11_weight_recovery.ipynb`** | Interaction-weight calibration | Thin report over `tools.weight_calibration`: hidden-policy recovery and unseen-item ranking for production, learned and uniform weights across five seeds. |

---

## Notebook Guidelines

If you add a new notebook here:
- **State the question up front**: start with a short markdown cell explaining what you're testing and what a good answer looks like.
- **Wrap up with clear takeaways**: end with a brief markdown cell summarizing the findings and what decision was made.
- **Keep outputs compact**: we commit notebooks to git, so avoid printing massive tables or raw embedding vectors. Use `.describe()`, summary counts, and small plots so diffs remain clean.
