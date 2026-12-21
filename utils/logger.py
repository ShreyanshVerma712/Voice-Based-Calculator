"""Rotating file logger with automatic API key redaction."""

from __future__ import annotations

import logging
import re
from logging.handlers import RotatingFileHandler
from pathlib import Path

from config import APP_NAME, get_app_data_dir

_API_KEY_PATTERN = re.compile(r"(AIza[0-9A-Za-z\-_]{20,})")


class _RedactingFilter(logging.Filter):
    """Prevent accidental API key leaks in log files."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            msg = record.getMessage()
            if _API_KEY_PATTERN.search(msg):
                record.msg = _API_KEY_PATTERN.sub("[REDACTED_API_KEY]", msg)
                record.args = ()
        except Exception:
            pass
        return True


def get_log_dir() -> Path:
    log_dir = get_app_data_dir() / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    return log_dir


def setup_logging(level: int = logging.INFO) -> logging.Logger:
    logger = logging.getLogger(APP_NAME)
    if logger.handlers:
        return logger

    logger.setLevel(level)

    formatter = logging.Formatter(
        "%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    try:
        log_file = get_log_dir() / "voice_calc_pet.log"
        file_handler = RotatingFileHandler(
            log_file, maxBytes=2 * 1024 * 1024, backupCount=3, encoding="utf-8"
        )
        file_handler.setFormatter(formatter)
        file_handler.addFilter(_RedactingFilter())
        logger.addHandler(file_handler)
    except OSError:
        pass

    console_handler = logging.StreamHandler()
    console_handler.setFormatter(formatter)
    console_handler.addFilter(_RedactingFilter())

    logger.addHandler(console_handler)
    logger.propagate = False
    return logger


def get_logger(name: str) -> logging.Logger:
    base = setup_logging()
    return base.getChild(name)
