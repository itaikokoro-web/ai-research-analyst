"""Правила доказательности. Здесь нет обращений к модели: одни данные — один ответ."""

import re
from collections.abc import Iterable
from itertools import combinations

from research.schemas import Claim, Confidence, Source
from research.text import normalize

OUTDATED_AFTER_YEARS = 3

_YEAR = re.compile(r"(?<!\d)(?:19|20)\d{2}(?!\d)")

# Какими утверждениями можно подтверждать факт, прогноз и мнение.
# Прогноз и мнение не доказывают, что нечто уже произошло.
ACCEPTED_TYPES = {
    "fact": {"fact", "estimate"},
    "forecast": {"fact", "estimate", "forecast"},
    "opinion": {"fact", "estimate", "forecast", "opinion"},
}

_LEVELS: list[Confidence] = ["low", "medium", "high"]


def data_year(claim: Claim, source: Source) -> int | None:
    """К какому году относятся данные. None, если это неизвестно."""
    # У прогноза период — это будущее, поэтому его возраст считаем по публикации.
    places = [source.published_date or ""]
    if claim.type != "forecast":
        places = [claim.data_period or "", " ".join(claim.dates), *places]
    for place in places:
        if years := _YEAR.findall(place):
            return max(map(int, years))
    return None


def is_outdated(claim: Claim, source: Source, this_year: int) -> bool:
    """Данным больше трёх лет либо срок прогноза уже прошёл."""
    if claim.type == "forecast":
        target = _YEAR.findall(claim.data_period or "")
        if target and max(map(int, target)) < this_year:
            return True
    year = data_year(claim, source)
    return year is not None and this_year - year > OUTDATED_AFTER_YEARS


def effective_reliability(claim: Claim, source: Source) -> str:
    """Надёжность источника применительно к одному утверждению."""
    # Числа утверждения нет в цитате или источник не оценён: сильным это считать нельзя.
    if not claim.numbers_verified or source.reliability is None:
        return "low"
    return source.reliability


def independent_groups(
    claims: Iterable[Claim], sources: dict[str, Source], same_origin: list[set[str]]
) -> list[set[str]]:
    """Объединить источники с одними и теми же исходными данными.

    Десять пересказов одного отчёта — это одно подтверждение. `same_origin` — группы
    номеров утверждений, которые модель отнесла к одним данным: они могут только
    уменьшить число независимых источников, но не увеличить его.
    """
    claims = list(claims)
    groups = {claim.source_id: {claim.source_id} for claim in claims}
    for first, second in combinations(claims, 2):
        linked = any({first.id, second.id} <= origin for origin in same_origin)
        if linked or _share_data(first, second, sources):
            merged = groups[first.source_id] | groups[second.source_id]
            for source_id in merged:
                groups[source_id] = merged
    unique = []
    for group in groups.values():
        if group not in unique:
            unique.append(group)
    return unique


def _share_data(first: Claim, second: Claim, sources: dict[str, Source]) -> bool:
    a, b = sources[first.source_id], sources[second.source_id]
    if a.id == b.id or normalize(first.quote) == normalize(second.quote):
        return True
    if normalize(a.title).casefold() == normalize(b.title).casefold():
        return True  # одна работа, размещённая на двух сайтах

    names_a, names_b = _data_owners(first, a), _data_owners(second, b)
    if names_a & names_b:
        return True
    # На научных платформах лежат работы разных авторов, а сайт компании — один издатель.
    academic = any(s.quality and s.quality.source_type == "academic" for s in (a, b))
    same_site = a.site == b.site or a.site.endswith(f".{b.site}") or b.site.endswith(f".{a.site}")
    return same_site and not academic


def _data_owners(claim: Claim, source: Source) -> set[str]:
    """Чьи это данные: названный первоисточник, иначе сам издатель."""
    if claim.original_source:
        return {normalize(claim.original_source).casefold()}
    if source.quality and source.quality.publisher and source.quality.source_type != "academic":
        return {normalize(source.quality.publisher).casefold()}
    return set()


def rate_strength(
    claim_type: str,
    support_levels: list[str],
    contradiction_levels: list[str],
    all_outdated: bool,
) -> Confidence:
    """Уровень доказательности.

    support_levels — лучшая надёжность в каждой НЕЗАВИСИМОЙ группе источников «за»,
    contradiction_levels — то же для источников «против».
    """
    if not support_levels:
        return "insufficient"

    solid = [level for level in support_levels if level in ("high", "medium")]
    if len(solid) >= 2 and "high" in solid:
        level = 2
    elif "high" in solid or len(solid) >= 2:
        level = 1
    else:
        level = 0

    if any(item in ("high", "medium") for item in contradiction_levels):
        level = 0  # серьёзный источник спорит: пока не ясно, кто прав
    elif contradiction_levels:
        level -= 1
    if all_outdated:
        level -= 1
    # Будущее нельзя подтвердить полностью, а мнение остаётся мнением.
    ceiling = {"fact": 2, "forecast": 1, "opinion": 0}[claim_type]
    return _LEVELS[max(0, min(level, ceiling))]
