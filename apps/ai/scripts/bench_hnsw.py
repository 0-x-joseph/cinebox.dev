#!/usr/bin/env python3
"""Benchmark exact pgvector scan vs HNSW on the CineBox catalog.

For a random sample of catalog items, their own embeddings are used as queries.
Ground truth = exact scan (index scans disabled). Then, for each hnsw.ef_search
value, we measure recall@k against that ground truth and per-query latency.

Usage (from apps/ai, DB reachable at DATABASE_URL):
    PYTHONPATH=. .venv/bin/python scripts/bench_hnsw.py
    ... --column poster_embedding --queries 300 --k 10
    ... --content-type movie --iterative relaxed_order   # filtered-search test

Run it BEFORE and AFTER migrations/001_hnsw_indexes.sql: without the index, the
"HNSW" rows will show the same latency as exact and recall 1.0 (the planner has
nothing else to use), which is a useful sanity check in itself.
"""
from __future__ import annotations

import argparse
import os
import statistics
import sys
import time

import psycopg

DEFAULT_URL = "postgresql://postgres:postgres@localhost:5432/cinebox_ai"
COLUMNS = ("text_embedding", "poster_embedding")


# -----------------------------------------------------------------------
# Benchmark helpers
# -----------------------------------------------------------------------

def percentile(values: list[float], p: float) -> float:
    """Return the requested percentile of a sorted sample."""
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, round(p / 100 * (len(ordered) - 1)))]


def build_sql(column: str, content_type: str | None) -> str:
    """Build the SQL query for the selected scan mode."""
    type_clause = "AND content_type = %s" if content_type else ""
    return f"""
        SELECT tmdb_id, content_type
        FROM catalog_items
        WHERE {column} IS NOT NULL {type_clause}
        ORDER BY {column} <=> %s::vector
        LIMIT %s
    """


def run_queries(conn, sql, vectors, k, content_type):
    """Run one query repeatedly and return timing samples."""
    keysets, latencies = [], []
    for vec in vectors:
        params = ([content_type] if content_type else []) + [vec, k]
        start = time.perf_counter()
        rows = conn.execute(sql, params).fetchall()
        latencies.append((time.perf_counter() - start) * 1000)
        keysets.append({(r[0], r[1]) for r in rows})
    return keysets, latencies


# -----------------------------------------------------------------------
# Entry point
# -----------------------------------------------------------------------

def main() -> int:
    """Run the HNSW benchmark CLI."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--database-url", default=os.environ.get("DATABASE_URL", DEFAULT_URL))
    parser.add_argument("--column", choices=COLUMNS, default="text_embedding")
    parser.add_argument("--queries", type=int, default=200, help="number of sampled query vectors")
    parser.add_argument("--k", type=int, default=10)
    parser.add_argument("--ef-search", type=int, nargs="+", default=[10, 20, 40, 100, 200])
    parser.add_argument("--content-type", choices=("movie", "tv"), default=None,
                        help="add a content_type filter to stress post-filtering")
    parser.add_argument("--iterative", choices=("off", "relaxed_order", "strict_order"), default="off",
                        help="hnsw.iterative_scan mode (pgvector >= 0.8)")
    args = parser.parse_args()

    conn = psycopg.connect(args.database_url, autocommit=True)
    column = args.column

    version = conn.execute("SELECT extversion FROM pg_extension WHERE extname = 'vector'").fetchone()
    total = conn.execute(f"SELECT COUNT(*) FROM catalog_items WHERE {column} IS NOT NULL").fetchone()[0]
    index_defs = [
        r[0] for r in conn.execute(
            "SELECT indexdef FROM pg_indexes WHERE tablename = 'catalog_items' "
            "AND indexdef ILIKE %s AND indexdef ILIKE %s",
            ("%hnsw%", f"%{column}%"),
        ).fetchall()
    ]
    print(f"pgvector {version[0] if version else '?'} | rows with {column}: {total} | "
          f"k={args.k} | queries={args.queries} | filter={args.content_type or 'none'} | iterative={args.iterative}")
    print("HNSW index:", index_defs[0] if index_defs else "NONE FOUND (results below will be exact scans)")

    # Sample query vectors from the catalog itself (text form round-trips through ::vector).
    rows = conn.execute(
        f"SELECT {column}::text FROM catalog_items WHERE {column} IS NOT NULL "
        f"ORDER BY random() LIMIT %s",
        (args.queries,),
    ).fetchall()
    vectors = [r[0] for r in rows]
    if not vectors:
        print("No embeddings found, nothing to benchmark.")
        return 1

    sql = build_sql(column, args.content_type)

    # Show the plan once so we know which path the planner takes.
    plan_params = ([args.content_type] if args.content_type else []) + [vectors[0], args.k]
    plan = conn.execute("EXPLAIN " + sql, plan_params).fetchall()
    print("Plan (index scans enabled):", plan[0][0] if plan else "?")

    # Ground truth: force exact search.
    conn.execute("SET enable_indexscan = off")
    truth, exact_ms = run_queries(conn, sql, vectors[:5], args.k, args.content_type)  # warm-up
    truth, exact_ms = run_queries(conn, sql, vectors, args.k, args.content_type)
    conn.execute("SET enable_indexscan = on")

    if args.iterative != "off":
        try:
            conn.execute(f"SET hnsw.iterative_scan = '{args.iterative}'")
        except psycopg.Error as exc:
            print(f"iterative_scan unavailable ({exc.__class__.__name__}); continuing without it")

    header = f"{'mode':<22}{'recall@k':>10}{'p50 ms':>10}{'p95 ms':>10}{'mean rows':>11}"
    print("\n" + header)
    print("-" * len(header))
    print(f"{'exact (seq scan)':<22}{1.0:>10.3f}{statistics.median(exact_ms):>10.2f}"
          f"{percentile(exact_ms, 95):>10.2f}{statistics.mean(len(t) for t in truth):>11.1f}")

    for ef in args.ef_search:
        conn.execute(f"SET hnsw.ef_search = {int(ef)}")
        run_queries(conn, sql, vectors[:5], args.k, args.content_type)  # warm-up
        approx, ms = run_queries(conn, sql, vectors, args.k, args.content_type)
        recalls = [len(a & t) / max(1, len(t)) for a, t in zip(approx, truth)]
        print(f"{f'hnsw ef_search={ef}':<22}{statistics.mean(recalls):>10.3f}{statistics.median(ms):>10.2f}"
              f"{percentile(ms, 95):>10.2f}{statistics.mean(len(a) for a in approx):>11.1f}")

    print("\nRead it as: pick the smallest ef_search whose recall@k is >= ~0.97, then check p95.")
    print("'mean rows' < k means the index returned fewer rows than asked (filter / ef_search too small).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
