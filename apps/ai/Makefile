.PHONY: help up dev down build logs test test-local dump-seed shell

# Default target
all: up

help:
	@echo "CineSphere AI Service — Available Targets:"
	@echo "  make up          - Start all services in Docker (API + DB + Redis)"
	@echo "  make dev         - Hybrid dev: start DB + Redis in Docker, run API on host with hot-reload"
	@echo "  make down        - Stop all Docker containers"
	@echo "  make build       - Rebuild the ai-api Docker container image"
	@echo "  make logs        - Stream live logs from the ai-api container"
	@echo "  make test        - Run the test suite inside the Docker container"
	@echo "  make test-local  - Run the test suite on the host using .venv"
	@echo "  make dump-seed   - Export current catalog and embeddings to data/seed/cinesphere_seed.sql.gz"
	@echo "  make shell       - Open an interactive bash shell in the ai-api container"

# Starts all services in Docker (pre-seeded, fully containerized)
up:
	@echo "Starting CineSphere AI services in Docker..."
	docker compose up -d
	@echo "API ready at http://localhost:8000"

# Hybrid mode: background databases in Docker, API on host with live reload
dev:
	@echo "Starting database and Redis containers..."
	docker compose up -d ai-db redis
	@echo "Starting CineSphere AI API on http://127.0.0.1:8000 (hot-reload enabled)..."
	PYTHONPATH=. .venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload

# Stops all Docker containers
down:
	@echo "Stopping Docker containers..."
	docker compose down

# Builds or rebuilds the Docker image
build:
	@echo "Building CineSphere AI Docker image..."
	docker compose build

# Streams container logs
logs:
	docker compose logs -f ai-api

# Runs unit and integration tests inside the Docker container
test:
	@echo "Running tests inside Docker container..."
	docker compose run --rm ai-api python -m unittest discover -s tests

# Runs unit and integration tests on host virtualenv
test-local:
	@echo "Running tests on host Python..."
	PYTHONPATH=. .venv/bin/python -m unittest discover -s tests

# Exports current database into compressed seed file for fresh deployments
dump-seed:
	@echo "Exporting pre-embedded catalog to data/seed/cinesphere_seed.sql.gz..."
	mkdir -p data/seed
	docker exec ai-db pg_dump -U postgres -d cinesphere_ai --clean --if-exists --no-owner --no-privileges | gzip -9 > data/seed/cinesphere_seed.sql.gz
	@echo "Seed dump updated ($$(ls -lh data/seed/cinesphere_seed.sql.gz | awk '{print $$5}'))."

# Interactive shell inside the container
shell:
	docker compose run --rm ai-api bash
