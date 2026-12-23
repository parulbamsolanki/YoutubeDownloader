"""Small log file helper for the app."""

from __future__ import annotations

import logging
import os
from logging.handlers import RotatingFileHandler

from .settings import default_settings_path

_LOGGER_NAME = "ytdltk"


def log_path(base_dir: str | None = None) -> str:
    """Return the path of the app log file."""
    base = base_dir or os.path.dirname(default_settings_path())
    return os.path.join(base, "logs", "app.log")


def setup_logging(base_dir: str | None = None) -> str:
    """Open the rotating log file. Return its path."""
    path = log_path(base_dir)
    logger = logging.getLogger(_LOGGER_NAME)
    if logger.handlers:
        return path
    logger.setLevel(logging.INFO)
    logger.propagate = False
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        handler = RotatingFileHandler(
            path, maxBytes=1024 * 1024, backupCount=3, encoding="utf-8"
        )
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        logger.addHandler(handler)
    except OSError:
        logger.addHandler(logging.NullHandler())
    return path


def get_logger() -> logging.Logger:
    setup_logging()
    return logging.getLogger(_LOGGER_NAME)


class YtDlpLogger:
    """Adapter so yt-dlp writes to the app log, not to sys.stderr.

    Kivy replaces sys.stderr with a stream that has a string ``buffer``
    attribute. yt-dlp takes any ``buffer`` as a binary stream and crashes.
    """

    def __init__(self, logger: logging.Logger) -> None:
        self._logger = logger

    def debug(self, message: str) -> None:
        if not message.startswith("[debug]"):
            self._logger.debug("%s", message)

    def info(self, message: str) -> None:
        self._logger.info("%s", message)

    def warning(self, message: str) -> None:
        self._logger.warning("%s", message)

    def error(self, message: str) -> None:
        self._logger.error("%s", message)


def ytdlp_logger() -> YtDlpLogger:
    return YtDlpLogger(get_logger())
