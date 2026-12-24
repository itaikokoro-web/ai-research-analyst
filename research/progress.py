"""Ход исследования: что уже сделано и не попросил ли пользователь остановиться.

Конвейер записывает сюда свои шаги, интерфейс только читает. Поэтому конвейер
ничего не знает об интерфейсе.
"""

from dataclasses import dataclass, field
from threading import Event

from research.errors import StoppedError
from research.schemas import ResearchPlan

STAGES = {
    "plan": "План исследования",
    "search": "Поиск источников",
    "assess": "Оценка источников",
    "extract": "Извлечение утверждений",
    "evidence": "Сопоставление доказательств",
    "report": "Подготовка отчёта",
    "verify": "Проверка выводов",
}


@dataclass
class Progress:
    stage: str | None = None
    plan: ResearchPlan | None = None
    # None = этот шаг ещё не выполнен. Ноль означал бы «ничего не найдено».
    pages_found: int | None = None
    sources: int | None = None
    claims: int | None = None
    evidence: int | None = None
    warnings: list[str] = field(default_factory=list)
    stop: Event = field(default_factory=Event)

    def start(self, stage: str) -> None:
        self.stage = stage
        if self.stop.is_set():
            raise StoppedError()

    def warn(self, *messages: str) -> None:
        self.warnings.extend(m for m in messages if m not in self.warnings)
