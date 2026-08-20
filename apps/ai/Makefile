.PHONY: dev down test

# Starts the databases and the API server with live-reloading enabled
dev:
	@echo "Starting Docker containers (PostgreSQL + Redis)..."
	docker compose up -d
	@echo "Starting CineSphere AI API on http://127.0.0.1:8000..."
	PYTHONPATH=. .venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload

# Stops the Docker containers
down:
	@echo "Stopping Docker containers..."
	docker compose down

# Runs the unit test suite
test:
	PYTHONPATH=. .venv/bin/python -m unittest discover -s tests
