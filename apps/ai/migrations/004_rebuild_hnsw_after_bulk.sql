-- 004_rebuild_hnsw_after_bulk.sql
-- Recreates HNSW vector indexes after bulk catalog ingestion and embedding runs.
--
-- Note: Run outside a transaction block (psql default), e.g.:
--   docker exec -i ai-db psql -U postgres -d cinesphere_ai < migrations/004_rebuild_hnsw_after_bulk.sql

-- Session settings to accelerate index construction
SET maintenance_work_mem = '1GB';
SET max_parallel_maintenance_workers = 4;

-- Drop existing/stale indexes before rebuilding
DROP INDEX CONCURRENTLY IF EXISTS idx_catalog_text_hnsw;
DROP INDEX CONCURRENTLY IF EXISTS idx_catalog_poster_hnsw;

-- 1) Text embeddings (384-d, cosine distance). Rebuilt with ef_construction = 128 for 30K catalog.
CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_catalog_text_hnsw
    ON catalog_items USING hnsw (text_embedding vector_cosine_ops)
    WITH (m = 16, ef_construction = 128);

-- 2) Poster embeddings (512-d, cosine distance). Rebuilt with ef_construction = 128.
CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_catalog_poster_hnsw
    ON catalog_items USING hnsw (poster_embedding vector_cosine_ops)
    WITH (m = 16, ef_construction = 128);

-- 3) Cast lookup index
CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_people_person
    ON catalog_item_people (person_tmdb_id);

-- Update statistics for PostgreSQL query planner
ANALYZE catalog_items;
ANALYZE catalog_item_people;
