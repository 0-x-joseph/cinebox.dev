.PHONY: help up down restart build logs ps migrate test clean up-full seed-download catalog-status

help:
	@echo "Available commands:"
	@echo "  make up		 		Start the application"
	@echo "  make down		 		Stop the application"
	@echo "  make restart	 		Restart the application"
	@echo "  make build      		Rebuild all container images"
	@echo "  make logs		 		Follow logs for all containers"
	@echo "  make ps		 		Show container status"
	@echo "  make migrate	 		Run backend database migrations manually"
	@echo "  make test		 		Run test suites across both services"
	@echo "  make clean		 		Tear down stack, and orphaned containers"
	@echo "	 make reset-data		Tear down stack, volumes, and orphaned containers"
	@echo "  make seed-download		Downloads the full seed only when it is missing or fails checksum verification."
	@echo "  make up-full	 		Full project mode: complete AI catalog for demos and realistic testing."
	@echo "  make catalog-status	Shows the catalog currently used by the running AI database."


up:
	docker compose up -d --build

seed-download:
	$(MAKE) -C apps/ai seed-download

up-full: seed-download
	docker compose -f docker-compose.yml -f docker-compose.ai-full.yml up -d --build

catalog-status:
	docker compose exec -T ai-db psql -U postgres -d cinesphere_ai -c "SELECT count(*) AS catalog_titles FROM catalog_items;"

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
	docker compose down --remove-orphans

reset-data:
	@echo "WARNING: This will delete Compose-managed volumes."
	@printf "Type DELETE to continue: "; \
	read answer; \
	test "$$answer" = "DELETE" || exit 1
	docker compose down -v --remove-orphans
