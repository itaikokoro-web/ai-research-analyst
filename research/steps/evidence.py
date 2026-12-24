"""Evidence Analysis: что источники говорят за и против каждого утверждения.

Модель только сопоставляет номера утверждений. Формулировки, цитаты и адреса берутся из
базы исследования, уровень доказательности считают правила из research/rules.py.
Поэтому на этом шаге не может появиться новый факт, цитата или источник.
"""

import logging
from datetime import date
from itertools import combinations, product
from typing import Literal

from pydantic import BaseModel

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


class ContradictionDraft(BaseModel):
    claim_id: str
    reason: Literal["genuine"] | DifferenceKind


class GroupDraft(BaseModel):
    main_claim_id: str
    supporting_claim_ids: list[str]
    contradicting: list[ContradictionDraft]


class HypothesisDraft(BaseModel):
    hypothesis_id: str
    claim_type: Literal["fact", "forecast", "opinion"]
    supporting_claim_ids: list[str]
    contradicting: list[ContradictionDraft]


class MappingDraft(BaseModel):
    """Ответ модели: только номера и виды связей, никакого текста."""

    groups: list[GroupDraft]
    hypotheses: list[HypothesisDraft]
    same_origin: list[list[str]]


def analyze_evidence(
    claims: list[Claim],
    sources: list[Source],
    plan: ResearchPlan,
    llm: LLMClient,
    model: str,
    today: date | None = None,
) -> EvidenceAnalysis:
    """Построить Evidence Mapping. `claims` должны пройти `verify_quotes`."""
    # Без проверенной цитаты утверждение не может быть доказательством.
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
            # Оценка величины — тоже утверждение о действительности, а не прогноз.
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
        )
    return builder.finish(plan)


def _build_prompt(claims: list[Claim], sources: list[Source], plan: ResearchPlan) -> str:
    questions = "\n".join(f"{item.id}. {item.text}" for item in plan.research_questions)
    hypotheses = "\n".join(
        f"H{number}. {item.hypothesis}" for number, item in enumerate(plan.key_metrics, 1)
    )
    by_id = {source.id: source for source in sources}
    lines = []
    for claim in claims:
        source = by_id[claim.source_id]
        details = [claim.question_id, source.id, source.site, claim.type,
                   f"период: {claim.data_period or 'не указан'}"]
        if claim.original_source:
            details.append(f"данные: {claim.original_source}")
        lines.append(f"{claim.id} [{'; '.join(details)}]\n{claim.statement}\nЦитата: {claim.quote}")
    methods = [f"{s.id}: {s.methodology_quote}" for s in sources if s.methodology_quote]
    text = "\n\n".join(lines)
    if methods:
        text += "\n\nМетодика источников:\n" + "\n".join(methods)
    return (
        f"Тема: {plan.research_topic}\nГеография: {plan.scope.geography}\n"
        f"Период: {plan.scope.time_period}\n\nВопросы:\n{questions}\n\n"
        f"Гипотезы:\n{hypotheses}\n\n{isolate_page('Утверждения', text)}"
    )


class _Builder:
    """Собирает результат по одному утверждению, проверяя каждый номер от модели."""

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
    ) -> None:
        reasons = {item.claim_id: item.reason for item in contradicting}
        # У главного утверждения есть собственная цитата, поэтому оно всегда «за».
        main_id = supporting[0] if question_id else None
        # Утверждение, названное и «за», и «против», ничего не доказывает.
        both = (set(supporting) & set(reasons)) - {main_id}
        pro = self._known([i for i in supporting if i not in both])
        contra = self._known([i for i in reasons if i not in both and i != main_id])

        accepted = rules.ACCEPTED_TYPES[claim_type]
        wrong_type = [claim for claim in pro if claim.type not in accepted]
        pro = [claim for claim in pro if claim.type in accepted]

        # Разные годы, страны и определения — не противоречие, а разные измерения.
        disputes = []
        differing = []
        for claim in contra:
            kind = self._check_reason(reasons[claim.id], claim, pro)
            if kind in ("genuine", "method"):
                disputes.append(claim)
            if kind != "genuine":
                differing.append((claim, kind))
        for claim, kind in differing:
            if pro and claim.source_id != pro[0].source_id:
                self.differences.append(
                    SourceDifference(evidence_id=item_id, kind=kind,
                                     source_ids=(pro[0].source_id, claim.source_id))
                )

        pro_groups, contra_groups = self._independent(pro), self._independent(disputes)
        outdated = bool(pro) and all(self._is_outdated(claim) for claim in pro)
        strength = rules.rate_strength(
            claim_type,
            [self._best(group, pro) for group in pro_groups],
            [self._best(group, disputes) for group in contra_groups],
            outdated,
        )
        self.items.append(
            EvidenceItem(
                id=item_id,
                question_id=question_id,
                claim=text,
                claim_type=claim_type,
                supporting_sources=[self._ref(claim) for claim in pro],
                contradicting_sources=[self._ref(claim) for claim in disputes],
                evidence_strength=strength,
                explanation=self._explain(
                    strength, claim_type, pro, pro_groups, disputes, contra_groups,
                    wrong_type, differing, outdated,
                ),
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
            gaps=self._find_gaps(plan),
            limitations=self._find_limitations(),
        )

    # --- Проверка ответа модели ---

    def _known(self, claim_ids: list[str]) -> list[Claim]:
        known = [i for i in dict.fromkeys(claim_ids) if i in self.claims]
        if len(known) < len(set(claim_ids)):
            logger.warning("Модель назвала несуществующие утверждения: они отброшены")
        return [self.claims[i] for i in known]

    def _check_reason(self, reason: str, claim: Claim, pro: list[Claim]) -> str:
        """Разницу методов признаём, только если методики обеих сторон известны."""
        if reason != "method":
            return reason
        described = self.sources[claim.source_id].methodology_quote and any(
            self.sources[other.source_id].methodology_quote for other in pro
        )
        return "method" if described else "genuine"

    # --- Правила ---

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

    # --- Результат ---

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
        wrong_type, differing, outdated,
    ) -> str:
        parts = []
        if pro:
            parts.append(f"За: {self._describe(pro, pro_groups)}.")
        else:
            parts.append("Ни один источник это не подтверждает.")
        if len(pro_groups) == 1:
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
        if any(self.sources[claim.source_id].truncated for claim in [*pro, *disputes]):
            cut = [c for c in [*pro, *disputes] if self.sources[c.source_id].truncated]
            parts.append(f"Прочитано не полностью: {self._source_ids(cut)}.")
        if claim_type == "forecast" and pro:
            parts.append("Это прогноз, поэтому уровень не выше среднего.")
        if claim_type == "opinion" and pro:
            parts.append("Это мнение, поэтому уровень не выше низкого.")
        return f"{LEVEL_NAMES[strength]}. {' '.join(parts)}"

    def _describe(self, claims: list[Claim], groups: list[set[str]]) -> str:
        """«независимых источников: 2 (S1 — высокая, S3 и S4 — средняя)»."""
        described = [
            f"{' и '.join(sorted(group, key=lambda i: int(i[1:])))} — "
            f"{RELIABILITY_NAMES[self._best(group, claims)]}"
            for group in groups
        ]
        return f"независимых источников {len(groups)}, надёжность: {'; '.join(described)}"

    @staticmethod
    def _source_ids(claims: list[Claim]) -> str:
        return ", ".join(dict.fromkeys(claim.source_id for claim in claims))

    def _find_gaps(self, plan: ResearchPlan) -> list[str]:
        answered = {claim.question_id for claim in self.claims.values()}
        gaps = [
            f"{question.id}: в источниках не найдено ответа на вопрос «{question.text}»"
            for question in plan.research_questions if question.id not in answered
        ]
        return gaps + [
            f"{item.id}: недостаточно данных для утверждения «{item.claim}»"
            for item in self.items if item.evidence_strength == "insufficient"
        ]

    def _find_limitations(self) -> list[str]:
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
                 for ref in [*item.supporting_sources, *item.contradicting_sources]}
        if hidden := len(self.claims) - len(shown):
            notes.append(f"Извлечено, но не вошло в карту как менее важное: {hidden} "
                         f"из {len(self.claims)} утверждений.")
        return notes
