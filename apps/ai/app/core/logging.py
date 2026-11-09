"""Structured ECS logging and request-scoped log context."""

from __future__ import annotations

import contextvars
import json
import logging
import os
import socket
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

import ecs_logging

from app.core.redaction import redact_text

# Request-scoped ECS context. `TelemetryMiddleware` binds it when a request starts and
# `RequestContextFilter` merges it into every record, so lines emitted from services,
# repositories or third-party libraries carry the same correlation fields as the access
# event instead of only the middleware's own line.
current_request_context: contextvars.ContextVar[dict[str, str] | None] = contextvars.ContextVar(
    "current_request_context", default=None
)


def bind_request_context(fields: dict[str, str | None]) -> contextvars.Token:
    """Bind request-scoped ECS fields for the current context; None values are dropped."""
    return current_request_context.set(
        {key: value for key, value in fields.items() if value is not None}
    )


def reset_request_context(token: contextvars.Token) -> None:
    """Clear request-scoped ECS context after a request."""
    current_request_context.reset(token)


class ECSFormatter(ecs_logging.StdlibFormatter):
    """Serialize records as the nested ECS document the backend emits.

    ``StdlibFormatter.format`` flattens ECS groups into dotted keys. Building the
    document with ``format_to_ecs`` keeps ``log``, ``service``, ``http``, ``url`` and
    the other groups nested, so both services index and parse the same raw shape.
    """

    def format_to_ecs(self, record: logging.LogRecord) -> dict[str, Any]:
        """Build the ECS document and redact free-text messages."""
        document = super().format_to_ecs(record)
        # Library loggers can embed request URLs in free-text messages. Sanitize
        # them here so credentials never reach a log line, whatever emitted them.
        if isinstance(document.get("message"), str):
            document["message"] = redact_text(document["message"])
        return document

    def format(self, record: logging.LogRecord) -> str:
        """Serialize the ECS document as compact, key-sorted JSON."""
        document = self.format_to_ecs(record)
        timestamp = document.pop("@timestamp", None)
        ordered: dict[str, Any] = {}
        if timestamp is not None:
            ordered["@timestamp"] = timestamp
        ordered.update(document)
        return json.dumps(
            ordered,
            sort_keys=True,
            separators=(",", ":"),
            default=repr,
            ensure_ascii=self.ensure_ascii,
        )


class RequestContextFilter(logging.Filter):
    """Copy request-scoped ECS fields onto every record emitted during a request."""

    def filter(self, record: logging.LogRecord) -> bool:
        """Copy request context fields onto the current log record."""
        context = current_request_context.get()
        if context:
            for key, value in context.items():
                record.__dict__.setdefault(key, value)

        status_code = getattr(record, "status_code", None)
        if status_code is not None:
            record.__dict__.setdefault("http.response.status_code", status_code)
        return True


def _build_formatter() -> ECSFormatter:
    """Build the ECS formatter with the same metadata the backend configures."""
    return ECSFormatter(
        extra={
            "service.name": "ai",
            "service.environment": os.getenv("ENVIRONMENT", "development"),
            "event.dataset": "ai.application",
            "host.name": socket.gethostname(),
        },
        exclude_fields=[
            "request",
            "response",
            "status_code",
            "server_time",
            "log.original",
        ],
    )


def _remove_handlers(root_logger: logging.Logger) -> None:
    """Close and detach every handler from the root logger."""
    for handler in list(root_logger.handlers):
        handler.close()
        root_logger.removeHandler(handler)


def setup_logging(
    log_level: str | None = None,
    log_file: str | None = None,
    force: bool = False,
) -> None:
    """
    Configures structured ECS JSON logging on two streams:
    1. Console handler on stdout, for container log monitoring.
    2. Rotating file handler on disk (e.g. data/logs/ai.log), for log shipping.
    """
    env_level = os.getenv("LOG_LEVEL", "INFO").upper()
    level = getattr(logging, (log_level or env_level).upper(), logging.INFO)

    file_path = log_file or os.getenv("AI_LOG_FILE", "data/logs/ai.log")
    root_logger = logging.getLogger()
    root_logger.setLevel(level)

    if force:
        _remove_handlers(root_logger)

    # 1. Console handler: the backend writes ECS JSON to stdout as well.
    if not any(
        isinstance(handler, logging.StreamHandler)
        and not isinstance(handler, RotatingFileHandler)
        for handler in root_logger.handlers
    ):
        console_handler = logging.StreamHandler(sys.stdout)
        console_handler.setLevel(level)
        console_handler.setFormatter(_build_formatter())
        console_handler.addFilter(RequestContextFilter())
        root_logger.addHandler(console_handler)

    # 2. Rotating JSON file handler
    if not any(isinstance(handler, RotatingFileHandler) for handler in root_logger.handlers):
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
            file_handler.setFormatter(_build_formatter())
            file_handler.addFilter(RequestContextFilter())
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
