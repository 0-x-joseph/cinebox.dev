# Planet Movie Recommendation Platform API

Backend API for the movie recommendation social platform.

Built with:
- Django
- Django REST Framework
- SimpleJWT
- Django Channels (WebSockets)
- PostgreSQL
- Daphne (ASGI)

---

# Overview

This service provides:
- User authentication
- User profiles
- Social features (follow/unfollow, block)
- Movie reviews and ratings
- Recommendation system APIs
- Notifications
- Reddit-style discussion posts (+1/-1 voting, hot ranking)
- Real-time chat (WebSockets) with presence

The application uses TMDB as a movie data provider but stores all platform-specific data internally.

---

# Tech Stack

- Python 3.13+
- Django 6
- Django REST Framework
- SimpleJWT
- Django Channels + Daphne
- PostgreSQL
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

## Using Daphne (ASGI)

```bash
poetry run daphne -b 127.0.0.1 -p 8000 core.asgi:application
```

`manage.py runserver` also serves the WebSockets: it uses `ASGI_APPLICATION`
through daphne when that package is installed. Daphne is what production runs on.

---

# Production

Run using Daphne (the container's entrypoint):

```bash
poetry run daphne -b 0.0.0.0 -p 8000 core.asgi:application
```

---

# Docker / Docker Compose

The full stack is defined in `docker-compose.yml` (run from `backend/`):

| Service | Image | Role |
|---|---|---|
| `nginx` | built from `docker/nginx/` | TLS-terminating reverse proxy, ports `80`/`443` — the only entrypoint |
| `api` | `api` (built from `docker/Dockerfile`) | Django API behind nginx, served by Daphne (ASGI) |
| `worker` / `beat` | `api` | Celery delivery worker + 10 s outbox drain tick |
| `migrate` | `api` | One-shot `migrate`; `api`/`worker` start only after it exits 0 |
| `db` | `postgres:16-alpine` | PostgreSQL (used when `DB_HOST` is set) |
| `redis-celery` | `redis:7-alpine` | Celery broker (`noeviction` + AOF) |
| `redis-channels` | `redis:7-alpine` | Django Channels layer — chat fan-out, group membership (`noeviction`) |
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
`REDIS_CHANNEL_URL`, `REDIS_CACHE_URL`, `ALLOWED_HOSTS`.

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

# Chat (WebSockets)

REST endpoints:

```txt
GET    /api/v1/chat/conversations/                          List my conversations
POST   /api/v1/chat/conversations/direct/                   Get or create a direct conversation
POST   /api/v1/chat/conversations/group/                    Create a group conversation
GET    /api/v1/chat/conversations/<id>/messages/            Message history (marks messages read)
GET    /api/v1/chat/presence/online/?ids=1,2,3              Online status for up to 200 users
```

WebSocket endpoints (proxied by nginx on `/ws/`, long timeouts):

```txt
ws://…/ws/chat/<conversation_id>/    Send/receive messages in a conversation
ws://…/ws/presence/                  Online/offline events + heartbeat
```

## WebSocket authentication

The access token travels in the `Sec-WebSocket-Protocol` header, never in the
query string (query strings end up in proxy access logs, which would leak
tokens). Two formats are accepted:

```txt
Sec-WebSocket-Protocol: jwt, <access_token>
Sec-WebSocket-Protocol: jwt.<access_token>
```

The server replies selecting the `jwt` subprotocol. A `?token=` query parameter
is rejected with close code `4401` (as are missing/invalid tokens).

## Frames

Client → server:

```json
{"action": "send", "body": "hello", "client_msg_id": "c1"}
{"action": "ping"}
{"action": "heartbeat"}
```

Server → client:

```json
{"type": "message", "message": {"id": 1, "conversation": 1, "sender": 8, "sender_username": "alice", "body": "hello", "created_at": "..."}, "client_msg_id": "c1"}
{"type": "error", "code": "blocked", "detail": "Messaging is not allowed between these users."}
{"type": "presence", "event": "online", "user_id": 8}
{"action": "pong"}
{"action": "heartbeat_ack", "online": true}
```

`client_msg_id` is echoed only to the sender, for optimistic-UI matching. Close
codes: `4401` unauthenticated, `4403` not a participant, `4404` conversation not
found. Messages between blocked users are refused (send) and not delivered
(receive). Both WS and REST chat endpoints are documented in Swagger/Redoc via
`drf-spectacular-websocket`.

---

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
├── posts/
├── reactions/
├── preferences/
├── chat/
├── .env.example
└── manage.py
```

---
