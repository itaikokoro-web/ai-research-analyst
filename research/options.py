"""What the user chooses before the start: depth, region, period."""

from dataclasses import dataclass
from datetime import date

from research.errors import InputError
from research.schemas import Depth, ResearchOptions
from research.text import one_line
from research.validation import validate_topic

MAX_LIMIT_LENGTH = 80  # for a region or period typed by hand


@dataclass(frozen=True)
class DepthLimits:
    """How much to search and read. More sources cost more and take longer."""

    name: str
    questions: str  # text for the planner
    max_queries: int
    max_results: int
    max_sources: int
    credits: int  # at most this many Tavily credits: searches and full texts
    cost_usd: float  # a guide for the user, not a limit


DEPTHS: dict[Depth, DepthLimits] = {
    "quick": DepthLimits("Быстрое", "ровно 5", 6, 30, 8, 9, 0.30),
    "standard": DepthLimits("Стандартное", "от 5 до 10, обычно 5–7", 10, 30, 15, 15, 0.40),
    "deep": DepthLimits("Глубокое", "от 8 до 10", 12, 45, 22, 17, 0.55),
}


def period_choices(today: date) -> list[str]:
    """Periods as specific years: a year from now "the last 3 years" would mean something else."""
    year = today.year
    return [
        f"{year - 1}–{year}",
        f"{year - 3}–{year}",
        f"{year - 5}–{year}",
        f"{year}–{year + 5}",
    ]


def check_options(options: ResearchOptions) -> ResearchOptions:
    """Clean the input or explain what is wrong with it. No paid requests yet."""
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
