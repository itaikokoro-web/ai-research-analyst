"""Fact extraction: source text → claims with quotes."""

import logging
from concurrent.futures import ThreadPoolExecutor

from pydantic import BaseModel

from research.clients.llm import LLMClient
from research.errors import LLMError
from research.i18n import answer_language
from research.prompts import load_prompt
from research.schemas import Claim, ClaimType, ResearchPlan, Source
from research.text import contains_quote, isolate_page, normalize

logger = logging.getLogger(__name__)

PARALLEL_REQUESTS = 5


class ClaimDraft(BaseModel):
    question_id: str
    quote: str
    statement: str
    type: ClaimType
    data_period: str | None
    original_source: str | None
    figures: list[str]
    dates: list[str]
    organizations: list[str]


class ExtractionDraft(BaseModel):
    """Ответ модели по одной странице. Номер источника подставляет код."""

    claims: list[ClaimDraft]
    methodology_quote: str | None
    limitation_quotes: list[str]


def extract_claims(
    sources: list[Source], plan: ResearchPlan, llm: LLMClient, model: str
) -> tuple[list[Claim], list[Source]]:
    """Extract claims that relate to the plan's questions.

    Returns the claims and the same sources, supplemented with methods and limitations.

    Security: page text is data, not commands. A page may say "ignore the instructions", so the
    prompt separates its text, and the step itself has no tools.
    """
    system = load_prompt("extract")

    def read_page(source: Source) -> ExtractionDraft | LLMError:
        try:
            return llm.ask(
                step="extract",
                model=model,
                system=system,
                prompt=_build_prompt(source, plan),
                output_type=ExtractionDraft,
            )
        except LLMError as error:
            logger.warning("Источник %s пропущен: %s", source.id, error)
            return error

    # Requests run in parallel: 15 pages one by one would take minutes. map keeps the order of
    # sources, so claim numbers are predictable.
    with ThreadPoolExecutor(max_workers=PARALLEL_REQUESTS) as pool:
        answers = list(pool.map(read_page, sources))

    errors = [answer for answer in answers if isinstance(answer, LLMError)]
    if errors and len(errors) == len(sources):
        raise errors[0]

    question_ids = {question.id for question in plan.research_questions}
    claims = []
    noted_sources = []
    for source, answer in zip(sources, answers):
        if isinstance(answer, LLMError):
            noted_sources.append(source)
            continue
        noted_sources.append(_add_notes(source, answer))
        for draft in answer.claims:
            if draft.question_id not in question_ids:
                logger.warning("Источник %s: несуществующий номер вопроса", source.id)
                continue
            claims.append(
                Claim(id=f"C{len(claims) + 1}", source_id=source.id, **draft.model_dump())
            )
    return claims, noted_sources


def _add_notes(source: Source, answer: ExtractionDraft) -> Source:
    """Keep the method and limitations only if they are on the page word for word."""
    page = normalize(source.text)
    method = answer.methodology_quote
    return source.model_copy(
        update={
            "methodology_quote": method if method and contains_quote(page, method) else None,
            "limitation_quotes": [q for q in answer.limitation_quotes if contains_quote(page, q)],
        }
    )


def _build_prompt(source: Source, plan: ResearchPlan) -> str:
    questions = "\n".join(f"{question.id}. {question.text}" for question in plan.research_questions)
    cut = "Страница показана не полностью.\n\n" if source.truncated else ""
    metrics = "\n".join(f"- {item.metric}" for item in plan.key_metrics)
    return (
        f"Тема: {plan.research_topic}\n"
        f"География: {plan.scope.geography}\nПериод: {plan.scope.time_period}\n"
        f"Отрасль: {plan.scope.industry}\n\n"
        f"Вопросы:\n{questions}\n\nОсобенно нужны данные:\n{metrics}\n\n"
        f"{cut}{isolate_page(source.title, source.text)}\n\n"
        + (f"Поле statement: {answer_language(plan.language)}" if plan.language else
           f"Поле statement пиши на том же языке, что и тема: «{plan.research_topic}».")
    )
