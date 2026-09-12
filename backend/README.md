# Planet Movie Recommendation Platform API

Backend API for the movie recommendation social platform.

Built with:
- Django
- Django REST Framework
- SimpleJWT
- PostgreSQL
- Uvicorn (ASGI)

---

# Overview

This service provides:
- User authentication
- User profiles
- Social features (follow/unfollow)
- Movie reviews and ratings
- Recommendation system APIs
- Notifications

The application uses TMDB as a movie data provider but stores all platform-specific data internally.

---

# Tech Stack

- Python 3.13+
- Django 6
- Django REST Framework
- SimpleJWT
- PostgreSQL
- Uvicorn
- Docker

---

# Requirements

- Python 3.14+
- PostgreSQL
- Poetry 2.x
- TMDB API Key

---

# Environment Variables

Copy the .env.example into `.env` file in the root directory.

Example:

```env
DEBUG=True

SECRET_KEY=your_secret_key

ALLOWED_HOSTS=localhost,127.0.0.1

DB_NAME=transcendence_api
DB_USER=postgres
DB_PASSWORD=postgres
DB_HOST=localhost
DB_PORT=5432
````

---

# Development Setup

## Clone repository

```bash
git clone
git checkout backend
cd backend
```

## Create virtual environment and install dependencies

Poetry manages the virtualenv (in `backend/.venv/`) and resolves everything
from `pyproject.toml` / `poetry.lock`:

```bash
poetry install
```

## Activate the environment (optional)

All commands below use `poetry run`, which needs no activation. If you prefer
an activated shell:

```bash
poetry shell
```

---

## Apply migrations

```bash
poetry run python manage.py migrate
```

---

## Create superuser

```bash
poetry run python manage.py createsuperuser
```

---

# Running the API

## Using Django development server

```bash
poetry run python manage.py runserver
```

Default:

* [http://127.0.0.1:8000](http://127.0.0.1:8000)

---

## Using Uvicorn (ASGI)

```bash
poetry run uvicorn core.asgi:application --reload
```

---

# Production

Run using Uvicorn:

```bash
poetry run uvicorn core.asgi:application --host 0.0.0.0 --port 8000
```

Recommended production setup:

```bash
gunicorn -k uvicorn.workers.UvicornWorker core.asgi:application
```

---

# Docker / Docker Compose

The full stack is defined in `docker-compose.yml` (run from `backend/`):

| Service | Image | Role |
|---|---|---|
| `nginx` | built from `docker/nginx/` | TLS-terminating reverse proxy, ports `80`/`443` — the only entrypoint |
| `api` | `api` (built from `docker/Dockerfile`) | Django API behind nginx |
| `worker` / `beat` | `api` | Celery delivery worker + 10 s outbox drain tick |
| `migrate` | `api` | One-shot `migrate`; `api`/`worker` start only after it exits 0 |
| `db` | `postgres:16-alpine` | PostgreSQL (used when `DB_HOST` is set) |
| `redis-celery` | `redis:7-alpine` | Celery broker (`noeviction` + AOF) |
| `redis-cache` | `redis:7-alpine` | Django cache (`allkeys-lru`, ephemeral) |

## Run the stack

```bash
cd backend
export SECRET_KEY=... TMDB_API_KEY=... AI_SERVICE_SECRET=...
export DB_NAME=... DB_USER=... DB_PASSWORD=...
docker compose up -d --build
docker compose ps
curl -k https://127.0.0.1/api/v1/health/ready/
```

Required env (compose fails fast if unset): `SECRET_KEY`, `TMDB_API_KEY`,
`AI_SERVICE_SECRET`, `DB_NAME`, `DB_USER`, `DB_PASSWORD`. Defaults that usually
need overriding per environment: `AI_SERVICE_URL`, `CELERY_BROKER_URL`,
`REDIS_CACHE_URL`, `ALLOWED_HOSTS`.

On first boot nginx generates a self-signed cert; mount real certs at
`/etc/nginx/certs/tls.crt` + `tls.key` (see `nginx/entrypoint.sh`).

## Useful commands

```bash
docker compose logs -f api          # follow API logs
docker compose logs worker          # delivery worker logs
docker compose exec api python manage.py createsuperuser
docker compose exec api python manage.py shell
docker compose down                 # stop, keep data
docker compose down -v              # stop and wipe volumes (fresh DB)
```
---

# Authentication

Authentication uses JWT tokens via SimpleJWT.

Endpoints:

```txt
POST /api/auth/register/
POST /api/auth/logout/
POST /api/auth/token/
POST /api/auth/token/refresh/
POST /api/auth/token/verify/
POST /api/auth/forgot-password/
POST /api/auth/reset-password/

```

All endpoints below are namespaced under `/api/v1/`.

---

# Social (Follow / Unfollow)

Endpoints:

```txt
POST /api/v1/social/toggle-follow/<user_id>/     Toggle follow/unfollow a user
GET  /api/v1/social/followers/<username>/        List a user's followers (paginated)
GET  /api/v1/social/followings/<username>/       List a user's followings (paginated)
GET  /api/v1/social/followers/<username>/count/  A user's follower count
GET  /api/v1/social/following/<username>/count/  A user's following count
```

---

# Notifications

Endpoints:

```txt
GET  /api/v1/notifications/<username>/           List a user's own notifications (paginated)
POST /api/v1/notifications/toggle-read/          Mark/unmark a notification as read
```

`POST /api/v1/notifications/toggle-read/` accepts a JSON body `{"id": <notification_id>}` and
toggles the `read` state of the given notification. Only the recipient may modify their own
notifications.

---

# API Response Format

## Success Response

```json
{
    "success": true,
    "status_code": 200,
    "message": "OK",
    "data": {
    },
    "errors": null,
    "meta": {
        "api_version": "v1",
        "request_id": "a6e26606-019f-4f06-b2ba-bbd39e2a133e",
        "timestamp": "2026-05-16T17:53:33.306896+00:00"
    }
}
```

## Error Response

```json
{
    "success": false,
    "status_code": 401,
    "message": "Unauthorized",
    "data": null,
    "errors": {
        "detail": "Token is expired",
        "code": "token_not_valid"
    },
    "meta": {
        "api_version": "v1",
        "request_id": "61f66aa6-7439-47ab-acd8-76fdca1ae9b6",
        "timestamp": "2026-05-16T17:53:01.596630+00:00"
    }
}
```

---

# Project Structure

```txt
backend/
├── core/
├── users/
├── media/
├── reviews/
├── activity/
├── social/
├── notifications/
├── .env
├── .env.example
└── manage.py
```

---
