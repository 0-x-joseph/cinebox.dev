from __future__ import annotations

import contextvars
from datetime import datetime, timezone
import logging
import os
from logging.handlers import RotatingFileHandler
from pathlib import Path
import uuid
from pythonjsonlogger import jsonlogger

current_request_id: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "current_request_id", default=None
)


class ECSJsonFormatter(jsonlogger.JsonFormatter):
    """
    Formats log records to comply with the DevOps ECS (Elastic Common Schema) JSON specification:
    {
      "@timestamp": "2026-09-26T11:05:14.456Z",
      "log.level": "INFO",
      "service.name": "ai",
      "log.logger": "cinesphere.api",
      "message": "...",
      "request.id": "...",
      "event.dataset": "ai.application"
    }
    """

    def add_fields(self, log_record: dict, record: logging.LogRecord, message_dict: dict) -> None:
        super().add_fields(log_record, record, message_dict)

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

        # 5. request.id: correlation ID from record / extra / contextvar / fallback UUID
        raw_req_id = (
            log_record.pop("request_id", None)
            or log_record.pop("request.id", None)
            or getattr(record, "request_id", None)
            or current_request_id.get()
        )
        log_record.pop("request_id", None)
        log_record.pop("request.id", None)
        if not raw_req_id:
            raw_req_id = str(uuid.uuid4())
        log_record["request.id"] = str(raw_req_id)

        # 6. event.dataset: ECS dataset classifier
        log_record["event.dataset"] = "ai.application"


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



    # Configure cinesphere namespace
    cinesphere_logger = logging.getLogger("cinesphere")
    cinesphere_logger.setLevel(level)

    # Suppress verbose third-party loggers
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    logging.getLogger("urllib3").setLevel(logging.WARNING)
