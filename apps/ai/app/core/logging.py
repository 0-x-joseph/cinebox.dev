from __future__ import annotations

import logging
import os
from logging.handlers import RotatingFileHandler
from pathlib import Path
from pythonjsonlogger import jsonlogger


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
            json_formatter = jsonlogger.JsonFormatter(
                "%(asctime)s %(name)s %(levelname)s %(message)s",
                datefmt="%Y-%m-%dT%H:%M:%SZ",
            )
            file_handler.setFormatter(json_formatter)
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
