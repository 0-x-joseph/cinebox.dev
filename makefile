.PHONY: help up down restart build logs ps migrate test clean

help:
	@echo "Available commands:"
	@echo "  make up		 Start the application"
	@echo "  make down		 Stop the application"
	@echo "  make restart	 Restart the application"
	@echo "  make build      Rebuild all container images"
	@echo "  make logs		 Follow logs for all containers"
	@echo "  make ps		 Show container status"
	@echo "  make migrate	 Run backend database migrations manually"
	@echo "  make test		 Run test suites across both services"
	@echo "  make clean		 Tear down stack, volumes, and orphaned containers"


up:
	docker compose up -d --build

down:
	docker compose down

restart:
	docker compose restart

build:
	docker compose build

logs:
	docker compose logs -f

ps:
	docker compose ps

migrate:
	docker compose run --rm migrate

test:
	@echo "==> Running backend Tests..."
	docker compose exec api python manage.py test
	@echo "==> Backend Tests completed."
	@echo "==> Running ai Tests..."
	docker compose exec ai-api python -m unittest discover -s tests
	@echo "==> Ai Tests completed."

clean:
	docker compose down -v --remove-orphans
