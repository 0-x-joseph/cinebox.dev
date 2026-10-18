.PHONY: help up up-full dev setup-dev clean-data down build logs test test-local bench dump-seed dump-seed-full seed-download shell

# Default target
all: up

help:
	@echo "CineBox AI Service — Available Targets:"
	@echo "  make up             - Start all services in Docker with small catalog seed (6k)"
	@echo "  make up-full        - Start all services in Docker with full catalog seed (32k)"
	@echo "  make dev            - Hybrid dev: start DB + Redis in Docker, run API on host with hot-reload"
	@echo "  make setup-dev      - Set up local Python virtualenv with CPU PyTorch and dev dependencies"
	@echo "  make clean-data     - Reset local postgres data directory safely via ephemeral container"
	@echo "  make down           - Stop all Docker containers"
	@echo "  make build          - Rebuild the ai-api Docker container image"
	@echo "  make logs           - Stream live logs from the ai-api container"
	@echo "  make test           - Run the test suite inside the Docker container"
	@echo "  make test-local     - Run the test suite on the host using .venv"
	@echo "  make bench          - Run HNSW vector search benchmark against the catalog"
	@echo "  make dump-seed      - Export small catalog seed to data/seed/cinebox_seed.sql.gz"
	@echo "  make dump-seed-full - Export full 32k catalog seed to data/seed-full/cinebox_seed_full.sql.gz"
	@echo "  make seed-download  - Download full catalog seed from SEED_FULL_URL into data/seed-full/"
	@echo "  make shell          - Open an interactive bash shell in the ai-api container"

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
	docker compose run --rm -v ./scripts:/app/scripts:ro -v ./app:/app/app:ro -v ./tests:/app/tests:ro -e TEST_DB_URL=postgresql://postgres:postgres@ai-db:5432/cinebox_ai_test ai-api python -m unittest discover -s tests

# Runs unit and integration tests on host virtualenv
test-local:
	@echo "Running tests on host Python..."
	PYTHONPATH=. .venv/bin/python -m unittest discover -s tests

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
