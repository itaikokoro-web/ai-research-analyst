"""Research planner: the user's topic → a structured research plan.

The model proposes the content, the code is responsible for the form: it checks that nothing
is empty, assigns numbers and limits the number of searches.
"""

import logging
import re
from datetime import date
from itertools import zip_longest
from typing import Literal, Self

from pydantic import BaseModel, Field, model_validator

from research.clients.llm import LLMClient
from research.errors import TopicError
from research.i18n import answer_language
from research.options import DEPTHS, DepthLimits
from research.prompts import load_prompt
from research.schemas import KeyMetric, ResearchPlan, ResearchQuestion, Scope, SearchQuery, Text

logger = logging.getLogger(__name__)

MAX_QUERIES = DEPTHS["standard"].max_queries  # every search costs 1 Tavily credit
# Search for original sources: usually up to 4 queries within the overall limit. With many
# questions, 2 more are added above it so that original sources do not disappear completely.
MAX_PRIMARY, MIN_PRIMARY = 4, 2

_DOMAIN = re.compile(r"([a-z0-9]([a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,}")


class PrimaryDraft(BaseModel):
    """Поиск первоисточника на сайтах, которые назвала модель."""

    query: Text
    domains: list[str]


class QuestionDraft(BaseModel):
    direction: Text
    text: Text
    queries: list[Text] = Field(min_length=1)
    primary: PrimaryDraft | None


class PlanDraft(BaseModel):
    research_topic: Text
    scope: Scope
    questions: list[QuestionDraft] = Field(min_length=5, max_length=10)
    preferred_source_types: list[Text] = Field(min_length=1)
    key_metrics: list[KeyMetric] = Field(min_length=1)
    potential_biases: list[Text] = Field(min_length=1)

    @model_validator(mode="after")
    def _questions_differ(self) -> Self:
        if len({question.text.casefold() for question in self.questions}) < len(self.questions):
            raise ValueError("вопросы повторяются")
        return self


class PlannerAnswer(BaseModel):
    """Ответ модели. Если он не проходит проверку, LLMClient спросит ещё раз."""

    status: Literal["ok", "too_broad", "unclear"]
    comment: str
    suggestions: list[Text]
    plan: PlanDraft | None

    @model_validator(mode="after")
    def _answer_is_complete(self) -> Self:
        if self.status == "ok" and self.plan is None:
            raise ValueError("тема принята, но плана нет")
        if self.status != "ok" and not self.suggestions:
            raise ValueError("тема отклонена, но варианты не предложены")
        return self


def create_plan(
    topic: str,
    llm: LLMClient,
    model: str,
    limits: DepthLimits = DEPTHS["standard"],
    geography: str | None = None,
    period: str | None = None,
    language: str | None = None,
) -> ResearchPlan:
    """Make a plan, or raise TopicError if the topic needs clarifying first.

    A topic that is too short is rejected earlier by `validate_topic`, for free. Length does not
    measure how broad a topic is, so the model judges that in the same request.
    """
    answer = llm.ask(
        step="plan",
        model=model,
        system=load_prompt("plan"),
        prompt=_build_prompt(topic, limits, geography, period, language),
        output_type=PlannerAnswer,
    )
    if answer.status != "ok":
        logger.info("Тема требует уточнения: %s", answer.status)
        reason = "слишком широкая" if answer.status == "too_broad" else "непонятна"
        raise TopicError(f"Тема {reason}. {answer.comment}".strip(), answer.suggestions)

    draft = answer.plan
    # Code writes the user's choice itself: the model could have rephrased it.
    chosen = {"geography": geography, "time_period": period}
    scope = draft.scope.model_copy(update={k: v for k, v in chosen.items() if v})
    return ResearchPlan(
        research_topic=draft.research_topic,
        scope=scope,
        research_questions=[
            ResearchQuestion(id=f"Q{number}", direction=item.direction, text=item.text)
            for number, item in enumerate(draft.questions, 1)
        ],
        search_queries=_choose_queries(draft.questions, limits.max_queries),
        preferred_source_types=draft.preferred_source_types,
        key_metrics=draft.key_metrics,
        potential_biases=draft.potential_biases,
        language=language,
    )


def _build_prompt(
    topic: str, limits: DepthLimits, geography: str | None, period: str | None,
    language: str | None = None,
) -> str:
    lines = [
        f"Сегодня {date.today().isoformat()}.",
        f"Число вопросов в плане: {limits.questions}.",
    ]
    if geography:
        lines.append(f"География задана пользователем: {geography}.")
    if period:
        lines.append(f"Период задан пользователем: {period}.")
    prompt = "\n".join(lines) + f"\n\nТема исследования: {topic}"
    if language:
        # Queries keep the language in which the best sources are found.
        prompt += (f"\n\n{answer_language(language)} Это относится ко всем полям, включая "
                   "research_topic, comment, suggestions и пометку «(предположение)», кроме "
                   "поисковых запросов: их язык выбирай по правилам для запросов.")
    return prompt


def _choose_queries(questions: list[QuestionDraft], max_queries: int) -> list[SearchQuery]:
    """Distribute the searches: original sources, then one query per question, then second ones.

    Original sources come first, which gives them priority when pages are selected.
    """
    primary = []
    for number, question in enumerate(questions, 1):
        domains = _clean_domains(question.primary.domains) if question.primary else []
        # Without sites this would be an ordinary search, and those already exist.
        if domains:
            primary.append(
                SearchQuery(
                    question_id=f"Q{number}", query=question.primary.query, domains=domains
                )
            )
    primary = primary[: min(MAX_PRIMARY, max(MIN_PRIMARY, max_queries - len(questions)))]
    limit = max(max_queries, len(primary) + len(questions))

    chosen: list[SearchQuery] = []
    seen: set[str] = set()
    for round_queries in zip_longest(*(question.queries for question in questions)):
        for number, query in enumerate(round_queries, 1):
            if (
                query is None
                or query.casefold() in seen
                or len(primary) + len(chosen) == limit
            ):
                continue
            seen.add(query.casefold())
            chosen.append(SearchQuery(question_id=f"Q{number}", query=query))
    return primary + chosen


def _clean_domains(domains: list[str]) -> list[str]:
    """Keep only correctly written domains: https://www.oecd.org/x → oecd.org."""
    clean = []
    for domain in domains:
        domain = domain.strip().lower().split("://")[-1].split("/")[0].removeprefix("www.")
        if _DOMAIN.fullmatch(domain) and domain not in clean:
            clean.append(domain)
    return clean
