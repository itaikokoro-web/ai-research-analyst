"""Evidence analysis: what sources say for and against each claim.

The model only matches claim numbers. Wording, quotes and addresses come from the research
data, and the rules in research/rules.py calculate the evidence strength. That is why no new
fact, quote or source can appear at this step.
"""

import logging
from datetime import date
from itertools import combinations, product
from typing import Literal

from pydantic import BaseModel, ConfigDict

from research import rules
from research.clients.llm import LLMClient
from research.prompts import load_prompt
from research.schemas import (
    Claim,
    DifferenceKind,
    EvidenceAnalysis,
    EvidenceItem,
    OutdatedClaim,
    ResearchPlan,
    Source,
    SourceDifference,
    SourceRef,
    SourceRelation,
)
from research.text import isolate_page

logger = logging.getLogger(__name__)

LEVEL_NAMES = {
    "high": "Высокий уровень",
    "medium": "Средний уровень",
    "low": "Низкий уровень",
    "insufficient": "Недостаточно данных",
}
RELIABILITY_NAMES = {"high": "высокая", "medium": "средняя", "low": "низкая"}


def ask_for_every_field(schema: dict) -> None:
    """The model must also fill in fields that have a default value."""
    schema["required"] = list(schema["properties"])


class ContradictionDraft(BaseModel):
    claim_id: str
    reason: Literal["genuine"] | DifferenceKind


class GroupDraft(BaseModel):
    main_claim_id: str
    supporting_claim_ids: list[str]
    contradicting: list[ContradictionDraft]


class HypothesisDraft(BaseModel):
    model_config = ConfigDict(json_schema_extra=ask_for_every_field)

    hypothesis_id: str
    claim_type: Literal["fact", "forecast", "opinion"]
    supporting_claim_ids: list[str]
    contradicting: list[ContradictionDraft]
    together_claim_ids: list[str] = []
    partial_claim_ids: list[str] = []


class MappingDraft(BaseModel):
    """Ответ модели: только номера и виды связей, никакого текста."""

    groups: list[GroupDraft]
    hypotheses: list[HypothesisDraft]
    same_origin: list[list[str]]


class RecheckAnswer(BaseModel):
    item_id: str
    status: Literal["confirmed", "partly", "refuted", "absent"]
    supporting_claim_ids: list[str]
    together_claim_ids: list[str]
    partial_claim_ids: list[str]
    contradicting_claim_ids: list[str]


class RecheckDraft(BaseModel):
    answers: list[RecheckAnswer]


def analyze_evidence(
    claims: list[Claim],
    sources: list[Source],
    plan: ResearchPlan,
    llm: LLMClient,
    model: str,
    today: date | None = None,
) -> EvidenceAnalysis:
    """Build the evidence map. `claims` must have passed `verify_quotes`."""
    # Without a verified quote a claim cannot be evidence.
    claims = [claim for claim in claims if claim.quote_verified]
    draft = MappingDraft(groups=[], hypotheses=[], same_origin=[])
    if claims:
        draft = llm.ask(
            step="evidence",
            model=model,
            system=load_prompt("evidence"),
            prompt=_build_prompt(claims, sources, plan),
            output_type=MappingDraft,
        )
    builder = _Builder(claims, sources, draft.same_origin, (today or date.today()).year)

    used_as_main = set()
    for group in draft.groups:
        main = builder.claims.get(group.main_claim_id)
        if main is None or main.id in used_as_main:
            logger.warning("Группа с неверным или повторным номером пропущена")
            continue
        used_as_main.add(main.id)
        builder.add(
            item_id=f"E{len(used_as_main)}",
            question_id=main.question_id,
            text=main.statement,
            # An estimate of a quantity is also a statement about reality, not a forecast.
            claim_type="fact" if main.type == "estimate" else main.type,
            supporting=[main.id, *group.supporting_claim_ids],
            contradicting=group.contradicting,
        )

    answers = {answer.hypothesis_id: answer for answer in draft.hypotheses}
    for number, metric in enumerate(plan.key_metrics, 1):
        answer = answers.get(f"H{number}")
        builder.add(
            item_id=f"H{number}",
            question_id=None,
            text=metric.hypothesis,
            claim_type=answer.claim_type if answer else "opinion",
            supporting=answer.supporting_claim_ids if answer else [],
            contradicting=answer.contradicting if answer else [],
            together=answer.together_claim_ids if answer else [],
            partial=answer.partial_claim_ids if answer else [],
        )
    return builder.finish(plan)


def recheck_unconfirmed(
    analysis: EvidenceAnalysis,
    claims: list[Claim],
    sources: list[Source],
    plan: ResearchPlan,
    llm: LLMClient,
    model: str,
    today: date | None = None,
) -> EvidenceAnalysis:
    """Check every "not enough data" against all collected claims.

    The first pass picks the main points and may miss an answer made of two quotes or found under
    another question. Again the model names only claim numbers, while the code sets the level and
    the quotes.
    """
    if not analysis.evidence_map or not claims:
        return analysis
    doubtful = [item for item in analysis.evidence_map
                if item.question_id is None and item.evidence_strength == "insufficient"]
    answered = {claim.question_id for claim in claims}
    unanswered = [q for q in plan.research_questions if q.id not in answered]
    if not doubtful and not unanswered:
        return analysis

    listed = "\n".join([*(f"{item.id}. {item.claim}" for item in doubtful),
                        *(f"{question.id}. {question.text}" for question in unanswered)])
    draft = llm.ask(
        step="recheck",
        model=model,
        system=load_prompt("recheck"),
        prompt=(f"Тема: {plan.research_topic}\n\nПоложения:\n{listed}\n\n"
                f"{isolate_page('Все собранные утверждения', _list_claims(claims, sources))}"),
        output_type=RecheckDraft,
    )
    answers = {answer.item_id: answer for answer in draft.answers}
    builder = _Builder(claims, sources, analysis.same_origin, (today or date.today()).year)
    changed = {}
    for item in doubtful:
        answer = answers.get(item.id)
        if answer is None or answer.status == "absent":
            continue
        # "Partly" never becomes "yes", whatever the model listed as support.
        partly = answer.status == "partly"
        direct = [] if partly or answer.status == "refuted" else answer.supporting_claim_ids
        together = [] if partly or answer.status == "refuted" else answer.together_claim_ids
        extra = [*answer.supporting_claim_ids, *answer.together_claim_ids] if partly else []
        against = dict.fromkeys(
            [*(ref.claim_id for ref in item.contradicting_sources), *answer.contradicting_claim_ids]
        )
        # A claim in favour outweighs an old record against: otherwise they would cancel out.
        against = [i for i in against if i not in {*direct, *together}]
        builder.add(
            item_id=item.id, question_id=None, text=item.claim, claim_type=item.claim_type,
            supporting=direct, together=together,
            partial=[*answer.partial_claim_ids, *extra],
            contradicting=[ContradictionDraft(claim_id=i, reason="genuine") for i in against],
        )
        changed[item.id] = builder.items[-1]
        logger.info("Повторная сверка: %s — %s", item.id, answer.status)

    found = {}  # questions whose answer was found among claims for other questions
    for question in unanswered:
        answer = answers.get(question.id)
        if answer and answer.status in ("confirmed", "partly"):
            ids = [*answer.supporting_claim_ids, *answer.together_claim_ids, *answer.partial_claim_ids]
            if known := builder.known(ids):
                found[question.id] = [claim.id for claim in known]

    items = [changed.get(item.id, item) for item in analysis.evidence_map]
    known_pairs = {(r.source_ids, r.kind) for r in analysis.relations}
    builder.items = items
    return analysis.model_copy(update={
        "evidence_map": items,
        "relations": [*analysis.relations,
                      *(r for key, r in builder.relations.items() if key not in known_pairs)],
        "gaps": builder.find_gaps(plan, found),
        "limitations": builder.find_limitations(),
    })


def _build_prompt(claims: list[Claim], sources: list[Source], plan: ResearchPlan) -> str:
    questions = "\n".join(f"{item.id}. {item.text}" for item in plan.research_questions)
    hypotheses = "\n".join(
        f"H{number}. {item.hypothesis}" for number, item in enumerate(plan.key_metrics, 1)
    )
    text = _list_claims(claims, sources)
    if methods := [f"{s.id}: {s.methodology_quote}" for s in sources if s.methodology_quote]:
        text += "\n\nМетодика источников:\n" + "\n".join(methods)
    return (
        f"Тема: {plan.research_topic}\nГеография: {plan.scope.geography}\n"
        f"Период: {plan.scope.time_period}\n\nВопросы:\n{questions}\n\n"
        f"Гипотезы:\n{hypotheses}\n\n{isolate_page('Утверждения', text)}"
    )


def _list_claims(claims: list[Claim], sources: list[Source]) -> str:
    by_id = {source.id: source for source in sources}
    lines = []
    for claim in claims:
        source = by_id[claim.source_id]
        details = [claim.question_id, source.id, source.site, claim.type,
                   f"период: {claim.data_period or 'не указан'}"]
        if claim.original_source:
            details.append(f"данные: {claim.original_source}")
        note = f"\nОговорка на странице: {claim.context_note}" if claim.context_note else ""
        lines.append(f"{claim.id} [{'; '.join(details)}]\n{claim.statement}{note}\n"
                     f"Цитата: {claim.quote}")
    return "\n\n".join(lines)


def describe_gap(item: EvidenceItem) -> str:
    """"No data", "partly confirmed" and "sources object" are different things."""
    if item.contradicting_sources and item.partial_sources:
        return (f"{item.id}: источники расходятся (частично за — "
                f"{_source_list(item.partial_sources)}; против — "
                f"{_source_list(item.contradicting_sources)}): «{item.claim}»")
    if item.contradicting_sources:
        ids = _source_list(item.contradicting_sources)
        return f"{item.id}: источники говорят обратное ({ids}) о положении «{item.claim}»"
    if item.partial_sources:
        ids = _source_list(item.partial_sources)
        return f"{item.id}: подтверждено лишь частично ({ids}): «{item.claim}»"
    return f"{item.id}: недостаточно данных для утверждения «{item.claim}»"


def _source_list(refs: list[SourceRef]) -> str:
    return ", ".join(dict.fromkeys(ref.source_id for ref in refs))


class _Builder:
    """Builds the result for one statement, checking every number the model gave."""

    def __init__(
        self, claims: list[Claim], sources: list[Source], same_origin: list[list[str]], year: int
    ):
        self.claims = {claim.id: claim for claim in claims}
        self.sources = {source.id: source for source in sources}
        self.same_origin = [set(group) for group in same_origin]
        self.year = year
        self.items: list[EvidenceItem] = []
        self.differences: list[SourceDifference] = []
        self.relations: dict[tuple, SourceRelation] = {}

    def add(
        self,
        item_id: str,
        question_id: str | None,
        text: str,
        claim_type: str,
        supporting: list[str],
        contradicting: list[ContradictionDraft],
        together: list[str] = (),
        partial: list[str] = (),
    ) -> None:
        # One claim is not a comparison: it either supports itself or it does not.
        together = [i for i in dict.fromkeys(together) if i in self.claims and i not in supporting]
        if len(together) == 1:
            supporting, together = [*supporting, *together], []
        reasons = {item.claim_id: item.reason for item in contradicting}
        # The main claim has its own quote, so it is always in favour.
        main_id = supporting[0] if question_id else None
        # A claim named both for and against proves nothing.
        both = ({*supporting, *together} & set(reasons)) - {main_id}
        pro = self.known([i for i in supporting if i not in both])
        chain = [] if both & set(together) else self.known(together)
        contra = self.known([i for i in reasons if i not in both and i != main_id])

        accepted = rules.ACCEPTED_TYPES[claim_type]
        wrong_type = [claim for claim in [*pro, *chain] if claim.type not in accepted]
        pro = [claim for claim in pro if claim.type in accepted]
        # A chain holds on every link: if one drops out, the conclusion no longer follows.
        if any(claim.type not in accepted for claim in chain):
            chain = []

        # Different years, countries and definitions are different measurements, not a
        # contradiction.
        disputes = []
        differing = []
        for claim in contra:
            kind = self._check_reason(reasons[claim.id], claim, [*pro, *chain])
            if kind in ("genuine", "method"):
                disputes.append(claim)
            if kind != "genuine":
                differing.append((claim, kind))
        for claim, kind in differing:
            first = next(iter([*pro, *chain]), None)
            if first and claim.source_id != first.source_id:
                self.differences.append(
                    SourceDifference(evidence_id=item_id, kind=kind,
                                     source_ids=(first.source_id, claim.source_id))
                )

        pro_groups, contra_groups = self._independent(pro), self._independent(disputes)
        shown = [*pro, *chain]
        # A document in force does not become outdated over time the way statistics do.
        settled = [c for c in pro if rules.is_settled(c, self.sources[c.source_id])]
        outdated = bool(shown) and not settled and all(self._is_outdated(c) for c in shown)
        levels = [self._best(group, pro) for group in pro_groups]
        if chain:
            levels.append(self._weakest(chain))
        strength = rules.rate_strength(
            claim_type, levels, [self._best(group, disputes) for group in contra_groups],
            outdated, bool(settled),
        )
        used = {claim.id for claim in [*shown, *disputes]}
        # Opinions and forecasts do not prove a fact, but they cannot be ignored: partial data.
        extra = [] if question_id else [claim.id for claim in wrong_type]
        partly = [claim for claim in self.known([*partial, *extra]) if claim.id not in used]
        self.items.append(
            EvidenceItem(
                id=item_id,
                question_id=question_id,
                claim=text,
                claim_type=claim_type,
                supporting_sources=[self._ref(claim) for claim in shown],
                contradicting_sources=[self._ref(claim) for claim in disputes],
                evidence_strength=strength,
                explanation=self._explain(
                    strength, claim_type, pro, pro_groups, disputes, contra_groups,
                    wrong_type, differing, outdated, chain, settled, partly,
                ),
                joint=bool(chain) and not pro,
                partial_sources=[self._ref(claim) for claim in partly],
            )
        )
        self._relate(item_id, pro, disputes)

    def finish(self, plan: ResearchPlan) -> EvidenceAnalysis:
        return EvidenceAnalysis(
            evidence_map=self.items,
            relations=list(self.relations.values()),
            differences=self.differences,
            outdated=[
                OutdatedClaim(
                    claim_id=claim.id,
                    source_id=claim.source_id,
                    year=rules.data_year(claim, self.sources[claim.source_id]),
                )
                for claim in self.claims.values() if self._is_outdated(claim)
            ],
            gaps=self.find_gaps(plan),
            limitations=self.find_limitations(),
            same_origin=[sorted(group) for group in self.same_origin],
        )

    # --- Checking the model's answer ---

    def known(self, claim_ids: list[str]) -> list[Claim]:
        known = [i for i in dict.fromkeys(claim_ids) if i in self.claims]
        if len(known) < len(set(claim_ids)):
            logger.warning("Модель назвала несуществующие утверждения: они отброшены")
        return [self.claims[i] for i in known]

    def _check_reason(self, reason: str, claim: Claim, pro: list[Claim]) -> str:
        """A difference in methods is accepted only if both sides' methods are known."""
        if reason != "method":
            return reason
        described = self.sources[claim.source_id].methodology_quote and any(
            self.sources[other.source_id].methodology_quote for other in pro
        )
        return "method" if described else "genuine"

    # --- Rules ---

    def _independent(self, claims: list[Claim]) -> list[set[str]]:
        return rules.independent_groups(claims, self.sources, self.same_origin)

    def _is_outdated(self, claim: Claim) -> bool:
        return rules.is_outdated(claim, self.sources[claim.source_id], self.year)

    def _best(self, group: set[str], claims: list[Claim]) -> str:
        levels = [
            rules.effective_reliability(claim, self.sources[claim.source_id])
            for claim in claims if claim.source_id in group
        ]
        return next(level for level in ("high", "medium", "low") if level in levels)

    def _weakest(self, chain: list[Claim]) -> str:
        levels = [rules.effective_reliability(c, self.sources[c.source_id]) for c in chain]
        return next(level for level in ("low", "medium", "high") if level in levels)

    # --- Result ---

    def _ref(self, claim: Claim) -> SourceRef:
        source = self.sources[claim.source_id]
        return SourceRef(
            source_id=source.id, claim_id=claim.id, url=source.url, quote=claim.quote,
            reliability=source.reliability, read_fully=not source.truncated,
        )

    def _relate(self, item_id: str, pro: list[Claim], disputes: list[Claim]) -> None:
        pairs = [(a, b, "agree") for a, b in combinations(pro, 2)]
        pairs += [(a, b, "contradict") for a, b in product(pro, disputes)]
        for first, second, kind in pairs:
            ids = tuple(sorted((first.source_id, second.source_id), key=lambda i: int(i[1:])))
            if ids[0] == ids[1]:
                continue
            relation = self.relations.setdefault(
                (ids, kind),
                SourceRelation(source_ids=ids, kind=kind, evidence_ids=[],
                               independent=len(self._independent([first, second])) == 2),
            )
            if item_id not in relation.evidence_ids:
                relation.evidence_ids.append(item_id)

    def _explain(
        self, strength, claim_type, pro, pro_groups, disputes, contra_groups,
        wrong_type, differing, outdated, chain, settled, partly,
    ) -> str:
        parts = []
        if chain:
            parts.append(
                f"Следует из сопоставления нескольких цитат: {self._source_ids(chain)}. "
                f"Уровень определяет самая слабая из них: {RELIABILITY_NAMES[self._weakest(chain)]}."
            )
        if pro:
            parts.append(f"За: {self._describe(pro, pro_groups)}.")
        elif partly:
            parts.append("Источники подтверждают это лишь частично: "
                         f"{self._source_ids(partly)}. Подтверждения всей формулировки нет.")
        elif disputes and not chain:
            parts.append("Собранные источники говорят обратное.")
        elif not chain:
            parts.append("Ни один источник это не подтверждает.")
        if settled:
            parts.append("Это содержание официального документа, взятое из него самого: "
                         f"второй источник не нужен ({self._source_ids(settled)}).")
        elif len(pro_groups) == 1 and not chain:
            many = len({claim.source_id for claim in pro}) > 1
            parts.append(
                "Все они опираются на одни и те же данные." if many
                else "Независимого подтверждения нет."
            )
        if disputes:
            parts.append(f"Против: {self._describe(disputes, contra_groups)}.")
            own = {claim.source_id for claim in pro}
            if inner := [claim for claim in disputes if claim.source_id in own]:
                parts.append(f"Источник приводит несовместимые данные сам: {self._source_ids(inner)}.")
        if wrong_type:
            ids = self._source_ids(wrong_type)
            parts.append(f"Не учтены прогнозы и мнения: они не доказывают факт ({ids}).")
        kinds = {"period": "период", "geography": "география", "definition": "определение",
                 "method": "методика"}
        for claim, kind in differing:
            parts.append(f"{claim.source_id} даёт другие данные, различается {kinds[kind]}.")
        if outdated:
            parts.append(f"Все данные старше {rules.OUTDATED_AFTER_YEARS} лет или срок прогноза прошёл.")
        elif pro and all(
            rules.data_year(claim, self.sources[claim.source_id]) is None for claim in pro
        ):
            unknown = "Дата прогноза неизвестна." if claim_type == "forecast" else "Период данных неизвестен."
            parts.append(unknown)
        if any(not claim.numbers_verified for claim in pro):
            ids = self._source_ids([claim for claim in pro if not claim.numbers_verified])
            parts.append(f"Часть чисел утверждения не найдена в цитате ({ids}).")
        for reason, group in self._adjusted([*pro, *chain]).items():
            parts.append(f"Вес снижен, {reason}: {self._source_ids(group)}.")
        for claim in [*pro, *chain]:
            if claim.context_note:
                parts.append(f"Оговорка на странице {claim.source_id}: {claim.context_note.rstrip('.')}.")
        if any(self.sources[claim.source_id].truncated for claim in [*pro, *disputes]):
            cut = [c for c in [*pro, *disputes] if self.sources[c.source_id].truncated]
            parts.append(f"Прочитано не полностью: {self._source_ids(cut)}.")
        if claim_type == "forecast" and pro:
            parts.append("Это прогноз, поэтому уровень не выше среднего.")
        if claim_type == "opinion" and pro:
            parts.append("Это мнение, поэтому уровень не выше низкого.")
        return f"{LEVEL_NAMES[strength]}. {' '.join(parts)}"

    def _adjusted(self, claims: list[Claim]) -> dict[str, list[Claim]]:
        """Why a claim weighs less than its source's reliability."""
        order = ["low", "medium", "high"]
        result: dict[str, list[Claim]] = {}
        for claim in claims:
            source = self.sources[claim.source_id]
            level, reason = rules.weigh_claim(claim, source)
            if reason and claim.numbers_verified and source.reliability \
                    and order.index(level) < order.index(source.reliability):
                result.setdefault(reason, []).append(claim)
        return result

    def _describe(self, claims: list[Claim], groups: list[set[str]]) -> str:
        """"independent sources: 2 (S1: high, S3 and S4: medium)"."""
        described = [
            f"{' и '.join(sorted(group, key=lambda i: int(i[1:])))} — "
            f"{RELIABILITY_NAMES[self._best(group, claims)]}"
            for group in groups
        ]
        return f"независимых источников {len(groups)}, надёжность: {'; '.join(described)}"

    @staticmethod
    def _source_ids(claims: list[Claim]) -> str:
        return ", ".join(dict.fromkeys(claim.source_id for claim in claims))

    def find_gaps(self, plan: ResearchPlan, found: dict[str, list[str]] | None = None) -> list[str]:
        """What the sources did not give. `found`: questions answered by the second look."""
        answered = {claim.question_id for claim in self.claims.values()} | set(found or {})
        gaps = [
            f"{question.id}: в источниках не найдено ответа на вопрос «{question.text}»"
            for question in plan.research_questions if question.id not in answered
        ]
        return gaps + [
            describe_gap(item) for item in self.items if item.evidence_strength == "insufficient"
        ]

    def find_limitations(self) -> list[str]:
        notes = [
            "Программа проверила, что цитаты есть в источниках. Что цитата подтверждает или "
            "опровергает утверждение по смыслу, определила модель: важные выводы стоит "
            "перепроверить по цитатам.",
            "Независимость источников определена по издателю, названному первоисточнику и "
            "содержанию. Обзоры могут частично опираться на одни и те же исследования, "
            "даже если это не указано на странице.",
        ]
        cut = [source.id for source in self.sources.values() if source.truncated]
        if cut:
            notes.append(f"Прочитаны не полностью: {', '.join(cut)}. В непрочитанной части "
                         "могут быть другие данные.")
        unrated = [source.id for source in self.sources.values() if source.reliability is None]
        if unrated:
            notes.append(f"Надёжность не оценена: {', '.join(unrated)}.")
        silent = set(self.sources) - {claim.source_id for claim in self.claims.values()}
        if silent:
            ids = ", ".join(sorted(silent, key=lambda i: int(i[1:])))
            notes.append(f"Не дали подтверждённых утверждений: {ids}.")
        shown = {ref.claim_id for item in self.items
                 for ref in [*item.supporting_sources, *item.contradicting_sources,
                             *item.partial_sources]}
        if hidden := len(self.claims) - len(shown):
            notes.append(f"Извлечено, но не вошло в карту как менее важное: {hidden} "
                         f"из {len(self.claims)} утверждений.")
        return notes
