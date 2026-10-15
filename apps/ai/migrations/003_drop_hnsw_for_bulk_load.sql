-- 003_drop_hnsw_for_bulk_load.sql
-- Temporarily drops HNSW vector indexes to optimize bulk ingestion and embedding throughput.
--
-- Maintaining HNSW graphs during massive sequential inserts incurs quadratic edge-swapping
-- and graph traversal overhead. Dropping them before bulk ingestion and recreating them
-- once on the complete dataset is orders of magnitude faster.

DROP INDEX CONCURRENTLY IF EXISTS idx_catalog_text_hnsw;
DROP INDEX CONCURRENTLY IF EXISTS idx_catalog_poster_hnsw;
