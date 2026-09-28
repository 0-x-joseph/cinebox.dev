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

# Logs, collectstatic, and Celery beat's default schedule/PID files must be
# writable by the runtime user. Dependencies can remain root-owned/readable.
RUN mkdir -p /app/logs /app/staticfiles \
    && chown app:app /app /app/logs /app/staticfiles

USER app:app

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health/ready/', timeout=5)"

# -v 0 disables Daphne's plain-text access log; the app emits an ECS access
CMD ["daphne", "-v", "0", "-b", "0.0.0.0", "-p", "8000", "core.asgi:application"]
