"""Что пользователь выбирает перед запуском: глубина, география, период."""

from dataclasses import dataclass
from datetime import date

from research.errors import InputError
from research.schemas import Depth, ResearchOptions
from research.text import one_line
from research.validation import validate_topic

MAX_LIMIT_LENGTH = 80  # для географии и периода, введённых вручную


@dataclass(frozen=True)
class DepthLimits:
    """Сколько искать и читать. Больше источников — дороже и дольше."""

    name: str
    questions: str  # текст для планировщика
    max_queries: int
    max_results: int
    max_sources: int
    credits: int  # не больше стольких кредитов Tavily: поиски и полные тексты
    cost_usd: float  # ориентир для пользователя, а не лимит


DEPTHS: dict[Depth, DepthLimits] = {
    "quick": DepthLimits("Быстрое", "ровно 5", 6, 30, 8, 9, 0.20),
    "standard": DepthLimits("Стандартное", "от 5 до 10, обычно 5–7", 10, 30, 15, 15, 0.25),
    "deep": DepthLimits("Глубокое", "от 8 до 10", 12, 45, 22, 17, 0.35),
}


def period_choices(today: date) -> list[str]:
    """Периоды конкретными годами: «последние 3 года» через год значили бы другое."""
    year = today.year
    return [
        f"{year - 1}–{year}",
        f"{year - 3}–{year}",
        f"{year - 5}–{year}",
        f"{year}–{year + 5}",
    ]


def check_options(options: ResearchOptions) -> ResearchOptions:
    """Очистить ввод или объяснить, что с ним не так. Платных запросов ещё нет."""
    return options.model_copy(update={
        "topic": validate_topic(options.topic),
        "geography": _clean(options.geography, "География"),
        "period": _clean(options.period, "Период"),
    })


def _clean(value: str | None, name: str) -> str | None:
    value = one_line(value or "")
    if len(value) > MAX_LIMIT_LENGTH:
        raise InputError(f"{name}: не больше {MAX_LIMIT_LENGTH} символов.")
    return value or None
