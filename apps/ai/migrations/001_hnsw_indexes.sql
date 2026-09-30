-- 001_hnsw_indexes.sql
-- Adds approximate-nearest-neighbour (HNSW) indexes to the CineSphere AI catalog.
--
-- Run OUTSIDE a transaction (CREATE INDEX CONCURRENTLY requirement), e.g.:
--   docker exec -i ai-db psql -U postgres -d cinesphere_ai < migrations/001_hnsw_indexes.sql
--
-- 1) Check the pgvector version first:
--      >= 0.5.0  HNSW available
--      >= 0.7.0  halfvec (optional memory optimisation at 100K+)
--      >= 0.8.0  hnsw.iterative_scan (fixes "filtered query returns too few rows")
SELECT extversion FROM pg_extension WHERE extname = 'vector';

-- 2) Text embeddings (384-d, all-MiniLM-L6-v2). Operator class must match the
--    <=> (cosine distance) operator used in app/repositories/catalog.py.
CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_catalog_text_hnsw
    ON catalog_items USING hnsw (text_embedding vector_cosine_ops)
    WITH (m = 16, ef_construction = 64);

-- 3) Poster embeddings (512-d, CLIP). Rows with NULL poster_embedding are simply
--    not indexed, which is what we want for a tiered catalog.
CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_catalog_poster_hnsw
    ON catalog_items USING hnsw (poster_embedding vector_cosine_ops)
    WITH (m = 16, ef_construction = 64);

-- 4) Not a vector index, but the by-cast query joins on person_tmdb_id and the
--    primary key of catalog_item_people starts with catalog_tmdb_id, so that
--    join cannot use it. Harmless at 6K titles, painful at 100K (~1-2M credit rows).
CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_people_person
    ON catalog_item_people (person_tmdb_id);

ANALYZE catalog_items;
ANALYZE catalog_item_people;

-- 5) Optional: default query-time recall knob for every new session on this DB.
--    Decide the value from the benchmark (scripts/bench_hnsw.py), do not guess.
-- ALTER DATABASE cinesphere_ai SET hnsw.ef_search = 100;
-- ALTER DATABASE cinesphere_ai SET hnsw.iterative_scan = 'relaxed_order';  -- pgvector >= 0.8

-- Rollback:
-- DROP INDEX CONCURRENTLY IF EXISTS idx_catalog_text_hnsw;
-- DROP INDEX CONCURRENTLY IF EXISTS idx_catalog_poster_hnsw;
-- DROP INDEX CONCURRENTLY IF EXISTS idx_people_person;
