"""Простой кеш: один ответ — один JSON-файл."""

import hashlib
import json
import logging
import os
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

logger = logging.getLogger(__name__)


class JsonCache:
    """Хранит ответы `days` дней. При days=0 кеш выключен."""

    def __init__(self, folder: Path, days: int):
        self._folder = folder
        self._max_age = timedelta(days=days)

    def get(self, key: str):
        """Вернуть сохранённые данные или None, если их нет или они устарели."""
        path = self._path(key)
        if not self._max_age or not path.exists():
            return None
        try:
            entry = json.loads(path.read_text(encoding="utf-8"))
            age = datetime.now(timezone.utc) - datetime.fromisoformat(entry["saved_at"])
            if entry["key"] == key and age < self._max_age:
                return entry["data"]
        except (OSError, ValueError, KeyError, TypeError):
            # Повреждённый кеш не должен ломать поиск: просто спросим API заново.
            logger.warning("Повреждённый файл кеша пропущен: %s", path.name)
        return None

    def set(self, key: str, data) -> None:
        if not self._max_age:
            return
        entry = {"key": key, "saved_at": datetime.now(timezone.utc).isoformat(), "data": data}
        try:
            self._folder.mkdir(parents=True, exist_ok=True)
            # Пишем во временный файл и переименовываем: сбой не оставит половину записи.
            with tempfile.NamedTemporaryFile(
                "w", encoding="utf-8", dir=self._folder, suffix=".tmp", delete=False
            ) as file:
                json.dump(entry, file, ensure_ascii=False)
            os.replace(file.name, self._path(key))
        except OSError as error:
            logger.warning("Не удалось записать кеш: %s", type(error).__name__)

    def _path(self, key: str) -> Path:
        # Хеш вместо текста запроса: в запросе могут быть недопустимые для файла символы.
        return self._folder / f"{hashlib.sha256(key.encode()).hexdigest()}.json"
