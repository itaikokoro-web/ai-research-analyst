"""Logging: short records to the console and to logs/app.log."""

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

from research.config import PROJECT_ROOT

LOGGER_NAME = "research"


def setup_logging(level: str = "INFO", log_dir: Path = PROJECT_ROOT / "logs") -> None:
    """Turn on application logs. Safe to call again.

    Only the `research` logger is configured, not the root one: otherwise detailed records of
    third-party libraries would end up in our file.
    """
    logger = logging.getLogger(LOGGER_NAME)
    logger.setLevel(level)
    # Streamlit reruns the script on every user action. Without this check handlers would pile up
    # and every record would be duplicated.
    if logger.handlers:
        return

    log_dir.mkdir(parents=True, exist_ok=True)
    formatter = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    handlers = [
        logging.StreamHandler(),
        # At most 1 MB per file and three old copies.
        RotatingFileHandler(
            log_dir / "app.log", maxBytes=1_000_000, backupCount=3, encoding="utf-8"
        ),
    ]
    for handler in handlers:
        handler.setFormatter(formatter)
        logger.addHandler(handler)
    logger.propagate = False
