FROM python:3.14-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    POETRY_NO_INTERACTION=1 \
    POETRY_VIRTUALENVS_IN_PROJECT=true \
    PATH="/app/.venv/bin:$PATH"

WORKDIR /app

RUN groupadd --gid 10001 app \
    && useradd --uid 10001 --gid app --create-home --shell /usr/sbin/nologin app

RUN pip install "poetry==2.4.1"

COPY pyproject.toml poetry.lock ./
RUN poetry install

COPY --chown=app:app . .

# Beat's PID, heartbeat and shelve schedule must not live in shared /tmp.
# A private runtime directory prevents other UIDs from planting files/symlinks.
RUN mkdir -p /app/logs /app/staticfiles /app/run/celery \
    && chown app:app /app /app/logs /app/staticfiles /app/run /app/run/celery \
    && chmod 0700 /app/run /app/run/celery

USER app:app

EXPOSE 8000

# This image is shared by api, worker, beat and migrate. Their role-specific
# health checks live in docker-compose.yml; Celery services do not serve HTTP.

# -v 0 disables Daphne's plain-text access log; the app emits an ECS access
CMD ["daphne", "-v", "0", "-b", "0.0.0.0", "-p", "8000", "core.asgi:application"]
