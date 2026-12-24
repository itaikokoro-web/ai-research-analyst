"""Логирование: краткие записи в консоль и в файл logs/app.log."""

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

from research.config import PROJECT_ROOT

LOGGER_NAME = "research"


def setup_logging(level: str = "INFO", log_dir: Path = PROJECT_ROOT / "logs") -> None:
    """Включить логи приложения. Повторный вызов безопасен.

    Настраиваем только логгер `research`, а не корневой: иначе в наш файл попали бы
    подробные записи сторонних библиотек.
    """
    logger = logging.getLogger(LOGGER_NAME)
    logger.setLevel(level)
    # Streamlit перезапускает скрипт при каждом действии пользователя. Без этой
    # проверки обработчики копились бы и каждая запись дублировалась.
    if logger.handlers:
        return

    log_dir.mkdir(parents=True, exist_ok=True)
    formatter = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    handlers = [
        logging.StreamHandler(),
        # Не больше 1 МБ на файл и трёх старых копий.
        RotatingFileHandler(
            log_dir / "app.log", maxBytes=1_000_000, backupCount=3, encoding="utf-8"
        ),
    ]
    for handler in handlers:
        handler.setFormatter(formatter)
        logger.addHandler(handler)
    logger.propagate = False
