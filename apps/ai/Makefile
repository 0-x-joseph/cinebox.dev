.PHONY: help up up-full dev setup-dev clean-data down build logs test test-local bench dump-seed dump-seed-full seed-download shell weights-calibrate

# Default target
all: up

help:
	@echo "CineBox AI Service — Available Targets:"
	@echo ""
	@echo "Development:"
	@echo "  make up             - Start all services in Docker with small catalog seed (6k)"
	@echo "  make up-full        - Start all services in Docker with full catalog seed (32k)"
	@echo "  make dev            - Hybrid dev: start DB + Redis in Docker, run API on host with hot-reload"
	@echo "  make setup-dev      - Set up local Python virtualenv with CPU PyTorch and dev dependencies"
	@echo "  make clean-data     - Reset local postgres data directory safely via ephemeral container"
	@echo "  make down           - Stop all Docker containers"
	@echo "  make build          - Rebuild the ai-api Docker container image"
	@echo "  make logs           - Stream live logs from the ai-api container"
	@echo "  make shell          - Open an interactive bash shell in the ai-api container"
	@echo ""
	@echo "Quality:"
	@echo "  make test           - Run the test suite inside the Docker container"
	@echo "  make test-local     - Run the test suite on the host using .venv"
	@echo "  make bench          - Run HNSW vector search benchmark against the catalog"
	@echo "  make weights-calibrate - Run the offline synthetic interaction-weight experiment"
	@echo ""
	@echo "Offline catalog build:"
	@echo "  make db-up          - Start only the database and Redis"
	@echo "  make db-down        - Stop only the database and Redis"
	@echo "  make db-init        - Create catalog and ingest_queue schemas"
	@echo "  make db-shell       - Open psql on the AI database"
	@echo "  make queue-build    - Build ingest_queue from TMDB daily exports"
	@echo "  make queue-status   - Show ingestion queue counts by status"
	@echo "  make ingest         - Drain ingest_queue from TMDB"
	@echo "  make embed-text     - Generate text embeddings for catalog items"
	@echo "  make embed-posters  - Download posters and generate CLIP embeddings"
	@echo "  make embed-all      - Run text and poster embedding pipelines"
	@echo "  make hnsw-drop      - Drop HNSW indexes before a bulk load"
	@echo "  make hnsw-rebuild   - Rebuild HNSW indexes after embeddings"
	@echo "  make catalog-stats  - Show catalog and embedding coverage"
	@echo "  make pipeline-status - Show queue, catalog and embedding status"
	@echo "  make offline-build  - Run the full offline pipeline (CONFIRM=1)"
	@echo "  make offline-smoke-test - Run a 10-title end-to-end pipeline in a separate DB"
	@echo "  make crawl          - Legacy non-queue TMDB source crawl"
	@echo ""
	@echo "Seed and release:"
	@echo "  make dump-seed      - Export small catalog seed to data/seed/cinebox_seed.sql.gz"
	@echo "  make dump-seed-full - Export full 32k catalog seed to data/seed-full/cinebox_seed_full.sql.gz"
	@echo "  make seed-download  - Download full catalog seed from SEED_FULL_URL into data/seed-full/"
	@echo "  make freeze-seed    - Show stats and export the small seed"
	@echo "  make freeze-full    - Show stats and export the full seed"

# Starts all services in Docker (pre-seeded with small 6k catalog, fully containerized)
up:
	@echo "Starting CineBox AI services in Docker (small seed)..."
	docker compose up -d
	@echo "API ready at http://localhost:8000"

# Starts all services in Docker with full 32k catalog seed override
up-full:
	@if [ ! -s data/seed-full/cinebox_seed_full.sql.gz ]; then \
		echo "Error: data/seed-full/cinebox_seed_full.sql.gz is missing or empty." >&2; \
		echo "Please run 'make seed-download' first." >&2; \
		exit 1; \
	fi
	@if [ -d data/pgdata ] && ( [ ! -r data/pgdata ] || [ -n "$$(ls -A data/pgdata 2>/dev/null)" ] ); then \
		echo "Warning: data/pgdata is not empty. PostgreSQL will not auto-restore the full seed into an existing database volume." >&2; \
		echo "If you want a fresh database from the full seed, remove data/pgdata (e.g. 'rm -rf data/pgdata') and run 'make up-full'." >&2; \
	fi
	@echo "Starting CineBox AI services in Docker (full 32k seed)..."
	docker compose -f docker-compose.yml -f docker-compose.full.yml up -d
	@echo "API ready at http://localhost:8000 (full catalog mode)"

# Hybrid mode: background databases in Docker, API on host with live reload
dev:
	@echo "Starting database and Redis containers..."
	docker compose up -d ai-db redis
	@echo "Starting CineBox AI API on http://127.0.0.1:8000 (hot-reload enabled)..."
	PYTHONPATH=. .venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload

# Sets up a local Python virtual environment with CPU PyTorch and dependencies
setup-dev:
	@echo "Creating local Python virtual environment in .venv..."
	python3 -m venv .venv
	@echo "Installing CPU PyTorch wheel and package dependencies..."
	.venv/bin/pip install --upgrade pip
	.venv/bin/pip install torch --index-url https://download.pytorch.org/whl/cpu
	.venv/bin/pip install -e ".[dev]"
	@echo "Local dev environment ready. Run 'make dev' to start."

# Stops all Docker containers
down:
	@echo "Stopping Docker containers..."
	docker compose down

# Resets the local postgres data directory safely without requiring host root permissions
clean-data: down
	@echo "Purging data/pgdata using ephemeral Alpine container..."
	docker run --rm -v "$$(pwd)/data/pgdata:/pgdata" alpine sh -c "rm -rf /pgdata/* /pgdata/.* 2>/dev/null || true"
	@echo "Postgres data directory purged. Run 'make up' or 'make up-full' to re-initialize."

# Builds or rebuilds the Docker image
build:
	@echo "Building CineBox AI Docker image..."
	docker compose build

# Streams container logs
logs:
	docker compose logs -f ai-api

# Runs unit and integration tests inside the Docker container
test:
	@echo "Ensuring test database and schemas are initialized..."
	@docker compose run --rm -v ./scripts:/app/scripts:ro -v ./app:/app/app:ro -v ./tests:/app/tests:ro ai-api python scripts/bootstrap_test_db.py
	@echo "Running tests inside Docker container..."
	docker compose run --rm -v ./scripts:/app/scripts:ro -v ./app:/app/app:ro -v ./tests:/app/tests:ro -v ./tools:/app/tools:ro -e TEST_DB_URL=postgresql://postgres:postgres@ai-db:5432/cinebox_ai_test ai-api python -m unittest discover -s tests

# Runs unit and integration tests on host virtualenv
test-local:
	@echo "Running tests on host Python..."
	PYTHONPATH=. .venv/bin/python -m unittest discover -s tests

# Runs the offline synthetic interaction-weight calibration experiment
weights-calibrate:
	@echo "Running offline synthetic interaction-weight calibration..."
	PYTHONPATH=. .venv/bin/python -m tools.weight_calibration.cli \
		--catalog-limit 3000 \
		--users 300 \
		--future-candidates 40 \
		--seed 42 \
		--output-dir data/weight_calibration

# Runs HNSW benchmark
bench:
	@echo "Running HNSW vector benchmark..."
	docker compose run --rm ai-api python scripts/bench_hnsw.py --column text_embedding --queries 200 --k 10

# Exports current database into compressed small seed file
dump-seed:
	@echo "Exporting pre-embedded catalog to data/seed/cinebox_seed.sql.gz..."
	mkdir -p data/seed
	docker exec ai-db pg_dump -U postgres -d cinebox_ai --clean --if-exists --no-owner --no-privileges --exclude-table-data=conversations --exclude-table-data=interactions | gzip -9 > data/seed/cinebox_seed.sql.gz
	@echo "Seed dump updated ($$(ls -lh data/seed/cinebox_seed.sql.gz | awk '{print $$5}'))."

# Exports current database into full seed file for release assets
dump-seed-full:
	@echo "Exporting full catalog and HNSW indexes to data/seed-full/cinebox_seed_full.sql.gz..."
	mkdir -p data/seed-full
	docker exec ai-db pg_dump -U postgres -d cinebox_ai --clean --if-exists --no-owner --no-privileges --exclude-table-data=conversations --exclude-table-data=interactions | gzip -9 > data/seed-full/cinebox_seed_full.sql.gz
	@echo "Full seed dump completed ($$(ls -lh data/seed-full/cinebox_seed_full.sql.gz | awk '{print $$5}'))."

# Downloads full seed from release assets (works for both private and public repos)
seed-download:
	@echo "Fetching full catalog seed (32.6k titles) from GitHub Releases..."
	python3 scripts/download_seed.py

# Interactive shell inside the container
shell:
	docker compose run --rm ai-api bash

# ==============================================================================
# Offline catalog build
#
# These targets build the catalog locally before a seed is frozen. They are
# intentionally separate from the online/run targets above.
# ==============================================================================

.PHONY: check-python db-up db-down db-init db-shell queue-status catalog-stats \
	queue-build ingest embed-text embed-posters embed-all hnsw-drop hnsw-rebuild \
	pipeline-status offline-build crawl freeze-seed freeze-full

PYTHON ?= .venv/bin/python
DB_SERVICE ?= ai-db
DB_NAME ?= cinebox_ai
DB_USER ?= postgres
OFFLINE_DATABASE_URL ?= postgresql://postgres:postgres@localhost:5432/$(DB_NAME)

QUEUE_MOVIES ?= 16000
QUEUE_TV ?= 12000
QUEUE_MIN_POPULARITY ?= 0
QUEUE_DATE ?=
QUEUE_DRY_RUN ?= 0

INGEST_LIMIT ?=
INGEST_CONCURRENCY ?= 12
INGEST_BATCH_SIZE ?= 500
INGEST_STALE_MINUTES ?= 30

EMBED_BATCH_SIZE ?= 256
EMBED_LIMIT ?=

POSTER_BATCH_SIZE ?= 50
POSTER_CONCURRENCY ?= 10
POSTER_IMAGE_SIZE ?= w342
POSTER_LIMIT ?=
POSTERS_DIR ?=

CRAWL_PAGES ?= 1
CRAWL_LIMIT ?=

CONFIRM ?= 0

check-python:
	@test -x "$(PYTHON)" || { \
		echo "Missing $(PYTHON). Run 'make setup-dev' first." >&2; \
		exit 1; \
	}

db-up:
	@echo "Starting database and Redis only..."
	docker compose up -d $(DB_SERVICE) redis
	@printf "Waiting for %s..." "$(DB_SERVICE)"
	@for i in $$(seq 1 60); do \
		if [ "$$(docker inspect -f '{{.State.Health.Status}}' $(DB_SERVICE) 2>/dev/null)" = "healthy" ]; then \
			echo " ready"; \
			exit 0; \
		fi; \
		sleep 1; \
	done; \
	echo " timed out"; \
	exit 1

db-down:
	@echo "Stopping database and Redis..."
	docker compose stop $(DB_SERVICE) redis

db-init: check-python
	@echo "Initializing catalog and ingest_queue schemas..."
	DATABASE_URL="$(OFFLINE_DATABASE_URL)" $(PYTHON) scripts/init_db.py

db-shell:
	docker exec -it $(DB_SERVICE) psql -U $(DB_USER) -d $(DB_NAME)

queue-status:
	@docker exec $(DB_SERVICE) psql -U $(DB_USER) -d $(DB_NAME) \
		-c "SELECT status, count(*) AS count FROM ingest_queue GROUP BY status ORDER BY status;"

catalog-stats:
	@docker exec $(DB_SERVICE) psql -U $(DB_USER) -d $(DB_NAME) \
		-c "SELECT count(*) AS total_items, count(*) FILTER (WHERE text_embedding IS NOT NULL) AS text_vectors, count(*) FILTER (WHERE poster_embedding IS NOT NULL) AS poster_vectors FROM catalog_items;" \
		-c "SELECT indexname FROM pg_indexes WHERE tablename = 'catalog_items' AND indexname LIKE '%hnsw%' ORDER BY indexname;"

queue-build: check-python
	@echo "Building ingest_queue from TMDB daily exports..."
	DATABASE_URL="$(OFFLINE_DATABASE_URL)" $(PYTHON) scripts/build_id_queue.py --movies $(QUEUE_MOVIES) --tv $(QUEUE_TV) --min-popularity $(QUEUE_MIN_POPULARITY) $(if $(QUEUE_DATE),--date $(QUEUE_DATE),) $(if $(filter 1 true yes,$(QUEUE_DRY_RUN)),--dry-run,)

ingest: check-python
	@echo "Draining ingest_queue from TMDB..."
	DATABASE_URL="$(OFFLINE_DATABASE_URL)" $(PYTHON) scripts/run_ingest.py --queue --concurrency $(INGEST_CONCURRENCY) --batch-size $(INGEST_BATCH_SIZE) --stale-minutes $(INGEST_STALE_MINUTES) $(if $(INGEST_LIMIT),--limit $(INGEST_LIMIT),)

embed-text: check-python
	@echo "Generating text embeddings..."
	DATABASE_URL="$(OFFLINE_DATABASE_URL)" $(PYTHON) scripts/run_embeddings.py --batch-size $(EMBED_BATCH_SIZE) $(if $(EMBED_LIMIT),--limit $(EMBED_LIMIT),)

embed-posters: check-python
	@echo "Generating poster embeddings..."
	DATABASE_URL="$(OFFLINE_DATABASE_URL)" $(PYTHON) scripts/run_poster_embeddings.py --batch-size $(POSTER_BATCH_SIZE) --concurrency $(POSTER_CONCURRENCY) --image-size $(POSTER_IMAGE_SIZE) $(if $(POSTER_LIMIT),--limit $(POSTER_LIMIT),) $(if $(POSTERS_DIR),--posters-dir $(POSTERS_DIR),)

embed-all:
	$(MAKE) embed-text
	$(MAKE) embed-posters

hnsw-drop:
	@echo "Dropping HNSW indexes before bulk ingestion..."
	docker exec -i $(DB_SERVICE) psql -U $(DB_USER) -d $(DB_NAME) < migrations/003_drop_hnsw_for_bulk_load.sql

hnsw-rebuild:
	@echo "Rebuilding HNSW indexes after embeddings..."
	docker exec -i $(DB_SERVICE) psql -U $(DB_USER) -d $(DB_NAME) < migrations/004_rebuild_hnsw_after_bulk.sql

pipeline-status: queue-status catalog-stats

crawl: check-python
	@echo "Running legacy source crawl..."
	DATABASE_URL="$(OFFLINE_DATABASE_URL)" $(PYTHON) scripts/run_ingest.py --persist --pages $(CRAWL_PAGES) $(if $(CRAWL_LIMIT),--limit $(CRAWL_LIMIT),)

offline-build:
	@if [ "$(CONFIRM)" != "1" ]; then \
		echo "This rebuilds the catalog. Pass CONFIRM=1 to continue." >&2; \
		echo "Example: make offline-build CONFIRM=1" >&2; \
		exit 1; \
	fi
	@echo "Running full offline catalog build..."
	$(MAKE) db-up
	$(MAKE) db-init
	$(MAKE) hnsw-drop
	$(MAKE) queue-build
	$(MAKE) ingest
	$(MAKE) embed-all
	$(MAKE) hnsw-rebuild
	$(MAKE) catalog-stats

freeze-seed:
	$(MAKE) catalog-stats
	$(MAKE) dump-seed

freeze-full:
	$(MAKE) catalog-stats
	$(MAKE) dump-seed-full

SMOKE_DB ?= cinebox_ai_test_pipeline
SMOKE_DATABASE_URL := postgresql://postgres:postgres@localhost:5432/$(SMOKE_DB)
SMOKE_QUEUE_MOVIES ?= 10
SMOKE_QUEUE_TV ?= 5
SMOKE_INGEST_LIMIT ?= 10
SMOKE_EMBED_LIMIT ?= 10
SMOKE_POSTER_LIMIT ?= 10
SMOKE_CONCURRENCY ?= 2

.PHONY: offline-smoke-test

offline-smoke-test:
	@echo "Running offline smoke test against $(SMOKE_DB)..."
	$(MAKE) db-up
	@echo "Resetting only $(SMOKE_DB)..."
	@docker exec $(DB_SERVICE) psql -U $(DB_USER) -d postgres -v ON_ERROR_STOP=1 \
		-c "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = '$(SMOKE_DB)' AND pid <> pg_backend_pid();" >/dev/null
	@docker exec $(DB_SERVICE) dropdb -U $(DB_USER) --if-exists $(SMOKE_DB)
	@docker exec $(DB_SERVICE) createdb -U $(DB_USER) $(SMOKE_DB)
	$(MAKE) db-init DB_NAME=$(SMOKE_DB) OFFLINE_DATABASE_URL=$(SMOKE_DATABASE_URL)
	$(MAKE) queue-build DB_NAME=$(SMOKE_DB) OFFLINE_DATABASE_URL=$(SMOKE_DATABASE_URL) QUEUE_MOVIES=$(SMOKE_QUEUE_MOVIES) QUEUE_TV=$(SMOKE_QUEUE_TV)
	$(MAKE) ingest DB_NAME=$(SMOKE_DB) OFFLINE_DATABASE_URL=$(SMOKE_DATABASE_URL) INGEST_LIMIT=$(SMOKE_INGEST_LIMIT) INGEST_CONCURRENCY=$(SMOKE_CONCURRENCY)
	$(MAKE) embed-text DB_NAME=$(SMOKE_DB) OFFLINE_DATABASE_URL=$(SMOKE_DATABASE_URL) EMBED_LIMIT=$(SMOKE_EMBED_LIMIT)
	$(MAKE) embed-posters DB_NAME=$(SMOKE_DB) OFFLINE_DATABASE_URL=$(SMOKE_DATABASE_URL) POSTER_LIMIT=$(SMOKE_POSTER_LIMIT) POSTER_CONCURRENCY=$(SMOKE_CONCURRENCY)
	$(MAKE) hnsw-rebuild DB_NAME=$(SMOKE_DB)
	$(MAKE) pipeline-status DB_NAME=$(SMOKE_DB)
	@echo "Offline smoke test complete. Inspect with: make pipeline-status DB_NAME=$(SMOKE_DB)"
