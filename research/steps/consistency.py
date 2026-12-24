"""Internal consistency: "no data" must not contradict the evidence map.

Two independent checks. Code finds cases visible in the records themselves: a conclusion says
"not confirmed" while its evidence is confirmed. Cases that depend on meaning are found by the
checking model in steps/verify.py: it sees all claims and names those that contradict.
"""

import re

from research.schemas import ConsistencyIssue, EvidenceItem, Report, ReportStatement

# A conclusion about missing data, not about the subject itself: "sources do not confirm", but not
# "the vaccine does not cause autism".
_NO_DATA = re.compile(
    r"не (?:подтвержда\w+|подтвержд[её]н\w*|найден\w*|нашл\w+|позволя\w+|да[юё]т\w* ответа)"
    r"|данных (?:недостаточно|нет|не хватает)|недостаточно данных|нет данных|ответа не найдено"
    r"|(?:do|does|did) not (?:confirm|show|establish|answer)|not confirmed|no evidence was found"
    r"|insufficient (?:data|evidence)|unconfirmed|not enough (?:data|evidence)"
    r"|не (?:підтверджу\w+|підтверджен\w*|знайден\w*|дають відповіді|дозволя\w+)"
    r"|даних (?:недостатньо|немає|бракує)|недостатньо даних|немає даних|відповіді не знайдено",
    re.IGNORECASE,
)


def claims_no_data(text: str) -> bool:
    return _NO_DATA.search(text) is not None


def find_conflicts(
    statement: ReportStatement, items: dict[str, EvidenceItem]
) -> ConsistencyIssue | None:
    """The conclusion says "no data" although each piece of its evidence has some support."""
    used = [items[number] for number in statement.evidence_ids if number in items]
    if not used or not claims_no_data(statement.text):
        return None
    # At least one unconfirmed or disputed piece of evidence makes the caveat appropriate.
    if any(not item.supporting_sources or item.contradicting_sources or item.partial_sources
           for item in used):
        return None
    # For claims found, the caveat may concern something else: "it grew, but no reason is given".
    if any(item.question_id is not None for item in used):
        return None
    return ConsistencyIssue(
        text=statement.text, found_by="code",
        claim_ids=list(dict.fromkeys(r.claim_id for i in used for r in i.supporting_sources)),
    )


def drop_false_gaps(report: Report) -> tuple[list[str], list[ConsistencyIssue]]:
    """Remove from the gaps whatever the map already confirms."""
    items = {item.id: item for item in report.analysis.evidence_map}
    gaps, issues = [], []
    for gap in report.analysis.gaps:
        item = items.get(gap.split(":", 1)[0])
        if item and item.supporting_sources:
            issues.append(ConsistencyIssue(
                text=gap, found_by="code", claim_ids=[r.claim_id for r in item.supporting_sources],
            ))
        else:
            gaps.append(gap)
    return gaps, issues
