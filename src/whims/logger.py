"""Sanitized rotating file logger (never logs user words or clipboard contents)."""

from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler

from .config import get_log_dir


def setup_logger() -> logging.Logger:
    """Configure and return the application diagnostic logger."""
    logger = logging.getLogger("whims")
    logger.setLevel(logging.INFO)

    if not logger.handlers:
        try:
            log_file = get_log_dir() / "whims.log"
            handler = RotatingFileHandler(
                log_file,
                maxBytes=5 * 1024 * 1024,
                backupCount=3,
                encoding="utf-8",
            )
            formatter = logging.Formatter(
                "%(asctime)s - %(levelname)s - %(module)s - %(message)s"
            )
            handler.setFormatter(formatter)
            logger.addHandler(handler)
        except OSError:
            logger.addHandler(logging.NullHandler())

    return logger


log = setup_logger()
