"""Evidence rules. No model is called here: the same data always gives the same answer."""

import re
from collections.abc import Iterable
from itertools import combinations

from research.schemas import Claim, Confidence, Source
from research.text import normalize

OUTDATED_AFTER_YEARS = 3

_YEAR = re.compile(r"(?<!\d)(?:19|20)\d{2}(?!\d)")

# Which claims can support a fact, a forecast and an opinion. A forecast or an opinion does not
# prove that something has already happened.
ACCEPTED_TYPES = {
    "fact": {"fact", "estimate"},
    "forecast": {"fact", "estimate", "forecast"},
    "opinion": {"fact", "estimate", "forecast", "opinion"},
}

_LEVELS: list[Confidence] = ["low", "medium", "high"]


def data_year(claim: Claim, source: Source) -> int | None:
    """The year the data refers to. None if unknown."""
    # The period of a forecast is the future, so its age is counted from publication.
    places = [source.published_date or ""]
    if claim.type != "forecast":
        places = [claim.data_period or "", " ".join(claim.dates), *places]
    for place in places:
        if years := _YEAR.findall(place):
            return max(map(int, years))
    return None


def is_outdated(claim: Claim, source: Source, this_year: int) -> bool:
    """The data is more than three years old, or the forecast date has passed."""
    if claim.type == "forecast":
        target = _YEAR.findall(claim.data_period or "")
        if target and max(map(int, target)) < this_year:
            return True
    year = data_year(claim, source)
    return year is not None and this_year - year > OUTDATED_AFTER_YEARS


def effective_reliability(claim: Claim, source: Source) -> str:
    """Weight of one claim: source reliability adjusted for the claim itself."""
    return weigh_claim(claim, source)[0]


def weigh_claim(claim: Claim, source: Source) -> tuple[str, str | None]:
    """Weight of a claim, and the reason if it differs from the source's reliability.

    A reliable source does not make every claim strong: an agency may retell someone else's data,
    while a blog may quote a law exactly.
    """
    if source.reliability is None:
        return "low", "источник не оценён"
    if not claim.numbers_verified:
        return "low", "часть чисел не найдена рядом с цитатой"
    if claim.basis is not None and claim.context_verified is None:
        return "low", "контекст цитаты не проверен"
    if claim.basis == "opinion" or claim.type == "opinion":
        return "low", "это мнение, а не данные"
    if is_settled(claim, source):
        return "high", "официальный первоисточник о содержании своего документа"
    if source.reliability == "high" and claim.basis == "retelling":
        return "medium", "пересказ чужих данных, а не первоисточник"
    if source.reliability == "high" and claim.context_note:
        return "medium", "на странице есть оговорка"
    return source.reliability, None


def is_settled(claim: Claim, source: Source) -> bool:
    """An official text about its own content: no second source is needed.

    The type of site is not enough. The source must publish the document itself, be recognised
    and not weak, and the claim must be about what the document says, not about its effects.
    """
    quality = source.quality
    return bool(
        claim.basis == "document" and claim.context_verified and claim.type == "fact"
        and quality and quality.source_type == "official" and quality.is_primary
        and quality.publisher_reputation == "recognized"
        and source.reliability in ("high", "medium")
    )


def independent_groups(
    claims: Iterable[Claim], sources: dict[str, Source], same_origin: list[set[str]]
) -> list[set[str]]:
    """Group sources that rely on the same original data.

    Ten retellings of one report are one confirmation. `same_origin` holds groups of claim
    numbers that the model tied to the same data: they can only reduce the number of independent
    sources, never increase it.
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
        return True  # one study published on two sites

    names_a, names_b = _data_owners(first, a), _data_owners(second, b)
    if names_a & names_b:
        return True
    # Research platforms host work by many authors, while a company site is one publisher.
    academic = any(s.quality and s.quality.source_type == "academic" for s in (a, b))
    same_site = a.site == b.site or a.site.endswith(f".{b.site}") or b.site.endswith(f".{a.site}")
    return same_site and not academic


def _data_owners(claim: Claim, source: Source) -> set[str]:
    """Whose data it is: the named original source, otherwise the publisher itself."""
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
    settled: bool = False,
) -> Confidence:
    """Evidence strength.

    support_levels: the best reliability in each INDEPENDENT group of sources in favour,
    contradiction_levels: the same for sources against,
    settled: the official text of the document in question is among those in favour.
    """
    if not support_levels:
        return "insufficient"

    solid = [level for level in support_levels if level in ("high", "medium")]
    if settled or len(solid) >= 2 and "high" in solid:
        level = 2
    elif "high" in solid or len(solid) >= 2:
        level = 1
    else:
        level = 0

    if any(item in ("high", "medium") for item in contradiction_levels):
        level = 0  # a serious source disagrees: it is not yet clear who is right
    elif contradiction_levels:
        level -= 1
    if all_outdated:
        level -= 1
    # The future cannot be fully confirmed, and an opinion remains an opinion.
    ceiling = {"fact": 2, "forecast": 1, "opinion": 0}[claim_type]
    return _LEVELS[max(0, min(level, ceiling))]
