FROM python:3.14-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    POETRY_NO_INTERACTION=1 \
    POETRY_VIRTUALENVS_IN_PROJECT=true \
    PATH="/app/.venv/bin:$PATH"

WORKDIR /app

RUN pip install "poetry==2.4.1"

COPY pyproject.toml poetry.lock ./
RUN poetry install

COPY . .

RUN mkdir -p /app/logs

# Swagger/Redoc assets for drf-spectacular(-websocket); nginx serves them
# from /static/ (see docker/nginx/nginx.conf). Settings are validated at
# import time, so the required env vars need throwaway values here.
RUN SECRET_KEY=build-only \
    ALLOWED_HOSTS=localhost \
    TMDB_API_KEY=build-only \
    TMDB_BASE_URL=https://api.themoviedb.org/3 \
    python manage.py collectstatic --noinput

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health/ready/', timeout=5)"

CMD ["daphne", "-b", "0.0.0.0", "-p", "8000", "core.asgi:application"]
