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
- Social features
- Movie reviews and ratings
- Recommendation system APIs

The application uses TMDB as a movie data provider but stores all platform-specific data internally.

---

# Tech Stack

- Python 3.13+
- Django
- Django REST Framework
- SimpleJWT
- PostgreSQL
- Uvicorn
- Docker

---

# Requirements

- Python 3.14+
- PostgreSQL
- pip
- virtualenv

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
cd backend
```

## Create virtual environment

```bash
python -m venv venv
```

## Activate virtual environment

### Linux / macOS

```bash
source venv/bin/activate
```

### Windows

```bash
venv\Scripts\activate
```

---

## Install dependencies

```bash
pip install -r requirements.txt
```

---

## Apply migrations

```bash
python manage.py migrate
```

---

## Create superuser

```bash
python manage.py createsuperuser
```

---

# Running the API

## Using Django development server

```bash
python manage.py runserver
```

Default:

* [http://127.0.0.1:8000](http://127.0.0.1:8000)

---

## Using Uvicorn (ASGI)

```bash
uvicorn core.asgi:application --reload
```

---

# Production

Run using Uvicorn:

```bash
uvicorn core.asgi:application --host 0.0.0.0 --port 8000
```

Recommended production setup:

```bash
gunicorn -k uvicorn.workers.UvicornWorker core.asgi:application
```

---

# Docker Notes

The service:

* exposes port `8000`
* requires PostgreSQL connection
* uses ASGI entrypoint

Recommended container startup command:

```bash
uvicorn core.asgi:application --host 0.0.0.0 --port 8000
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
├── .env
├── .env.example
└── manage.py
```

---
