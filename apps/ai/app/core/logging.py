from __future__ import annotations

import contextvars
import logging
import os
import socket
import uuid
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler
from pathlib import Path

from pythonjsonlogger import jsonlogger

from app.core.redaction import redact_text

current_request_id: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "current_request_id", default=None
)

# Request-scoped ECS context. `TelemetryMiddleware` binds it when a request starts and
# `ECSJsonFormatter` merges it into every record, so lines emitted from services,
# repositories or third-party libraries carry the same correlation fields as the access
# event instead of only the middleware's own line.
current_request_context: contextvars.ContextVar[dict[str, str] | None] = contextvars.ContextVar(
    "current_request_context", default=None
)


def bind_request_context(fields: dict[str, str | None]) -> contextvars.Token:
    """Bind request-scoped ECS fields for the current context; empty values are dropped."""
    return current_request_context.set({key: value for key, value in fields.items() if value})


def reset_request_context(token: contextvars.Token) -> None:
    current_request_context.reset(token)


class ECSJsonFormatter(jsonlogger.JsonFormatter):
    """
    Formats log records to comply with the Elastic Common Schema (ECS) JSON specification:
    {
      "@timestamp": "2026-10-16T01:39:51.297Z",
      "log.level": "INFO",
      "log.logger": "cinebox.telemetry",
      "message": "AI Request Completed",
      "service.name": "ai",
      "service.environment": "development",
      "host.name": "ai-api",
      "event.dataset": "ai.application",
      "http.request.id": "d5ce99cc-e915-4301-8060-1a23b9b1fbba",
      "http.request.method": "GET",
      "url.path": "/ai/recommend/for-you",
      "user.id": "4d7788a0-c635-4864-9515-458ac7b2a7f",
      "event.outcome": "success"
    }
    """

    def add_fields(self, log_record: dict, record: logging.LogRecord, message_dict: dict) -> None:
        super().add_fields(log_record, record, message_dict)

        # Library loggers can embed request URLs in free-text messages. Sanitize
        # them here so credentials never reach the log file, whatever emitted them.
        if isinstance(log_record.get("message"), str):
            log_record["message"] = redact_text(log_record["message"])

        # 1. @timestamp: ISO 8601 with 3-digit millisecond precision and UTC Z suffix
        dt = datetime.fromtimestamp(record.created, tz=timezone.utc)
        log_record["@timestamp"] = dt.strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"
        log_record.pop("asctime", None)

        # 2. log.level: normalized log level
        log_record["log.level"] = record.levelname
        log_record.pop("levelname", None)

        # 3. service.name: microservice identifier
        log_record["service.name"] = os.getenv("SERVICE_NAME", "ai")

        # 4. log.logger: logger namespace
        log_record["log.logger"] = record.name
        log_record.pop("name", None)

        # 5. http.request.id: correlation ID from record / extra / contextvar / fallback UUID
        raw_req_id = (
            log_record.pop("http.request.id", None)
            or log_record.pop("request_id", None)
            or log_record.pop("request.id", None)
            or getattr(record, "request_id", None)
            or current_request_id.get()
        )
        log_record.pop("request_id", None)
        log_record.pop("request.id", None)
        if not raw_req_id:
            raw_req_id = str(uuid.uuid4())
        log_record["http.request.id"] = str(raw_req_id)

        # 6. service.environment / host.name: deployment context for cross-service queries
        log_record["service.environment"] = os.getenv("ENVIRONMENT", "development")
        log_record["host.name"] = socket.gethostname()

        # 7. event.dataset: ECS dataset classifier
        log_record["event.dataset"] = "ai.application"

        # 8. Request-scoped context: route, client and user-agent for every record
        #    emitted while a request is in flight. Explicit `extra=` values win.
        request_context = current_request_context.get()
        if request_context:
            for key, value in request_context.items():
                log_record.setdefault(key, value)


def setup_logging(
    log_level: str | None = None,
    log_file: str | None = None,
    force: bool = False,
) -> None:
    """
    Configures structured JSON logging with dual output:
    1. Rotating file handler writing structured JSON lines to disk (e.g. data/logs/ai.log).
    2. Console stream handler outputting readable logs to stdout.
    """
    env_level = os.getenv("LOG_LEVEL", "INFO").upper()
    level = getattr(logging, (log_level or env_level).upper(), logging.INFO)

    file_path = log_file or os.getenv("AI_LOG_FILE", "data/logs/ai.log")
    root_logger = logging.getLogger()
    root_logger.setLevel(level)

    # 1. Configure console stream handler first to guarantee log output
    if not any(isinstance(h, logging.StreamHandler) and not isinstance(h, RotatingFileHandler) for h in root_logger.handlers):
        console_handler = logging.StreamHandler()
        console_handler.setLevel(level)
        console_formatter = logging.Formatter(
            "%(asctime)s [%(levelname)s] %(name)s: %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )
        console_handler.setFormatter(console_formatter)
        root_logger.addHandler(console_handler)

    if force:
        for h in list(root_logger.handlers):
            if isinstance(h, RotatingFileHandler):
                h.close()
                root_logger.removeHandler(h)

    # 2. Configure rotating JSON file handler
    if not any(isinstance(h, RotatingFileHandler) for h in root_logger.handlers):
        try:
            log_dir = Path(file_path).parent
            log_dir.mkdir(parents=True, exist_ok=True)
            file_handler = RotatingFileHandler(
                filename=str(file_path),
                maxBytes=10 * 1024 * 1024,  # 10 MB
                backupCount=5,
                encoding="utf-8",
            )
            file_handler.setLevel(level)
            file_handler.setFormatter(ECSJsonFormatter())
            root_logger.addHandler(file_handler)
        except Exception as exc:
            root_logger.warning(
                f"Failed to initialize rotating JSON file handler at {file_path}: {exc}. "
                "Continuing with console logging only."
            )



    # Configure cinebox namespace
    cinebox_logger = logging.getLogger("cinebox")
    cinebox_logger.setLevel(level)

    # Suppress verbose third-party loggers
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpx2").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    logging.getLogger("urllib3").setLevel(logging.WARNING)
