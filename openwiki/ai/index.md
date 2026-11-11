# Files

- [AI Analytics and Data Transfer](analytics-and-data-transfer.md) - Catalog, operations, and user taste analytics computations, plus AI-service export/import formats, limits, validation, and ownership rules.
- [AI Embeddings and JIT Enrichment](embeddings-and-jit.md) - Text and poster embedding models, document formulation, versions, HNSW tuning, just-in-time catalog ingestion, poster budgets, background jobs, and in-flight job ownership.
- [AI Ingestion, Schema, and Seeds](ingestion-and-data.md) - The pgvector catalog schema, ingestion queue lifecycle, TMDB normalization/quality gates, offline build pipelines, HNSW migrations, and small/full seed dump and restore behavior.
- [AI RAG Chat Pipeline](rag-chat.md) - Query expansion, history, embedding retrieval, the similarity-floor ladder, media intent, citation parsing/caps, provider failover, SSE generation, persistence, and fallback behavior for /ai/chat.
- [AI Recommendation Strategies](recommender.md) - Exact retrieval, scoring, fallback, and personalization behavior for by-description, by-cast, by-covers, and for-you recommendations, including JIT interactions and rate limiting.
- [AI Service Route Contracts](routes-and-contracts.md) - Complete FastAPI route inventory with request models, query constraints, authentication, response shapes, SSE/status behavior, and validation errors.
