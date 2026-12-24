"""Форматы данных, которыми обмениваются шаги.

Записи ссылаются друг на друга по номерам: доказательство (E1) → утверждение (C12) →
источник (S4). Эта цепочка и делает отчёт проверяемым.
"""

from datetime import datetime
from typing import Annotated, Literal, Self

from pydantic import BaseModel, Field, StringConstraints, model_validator

ClaimType = Literal["fact", "estimate", "forecast", "opinion"]
StatementKind = Literal["fact", "forecast", "analysis"]
DifferenceKind = Literal["period", "geography", "definition", "method"]
Reliability = Literal["high", "medium", "low"]
Reputation = Literal["recognized", "unknown", "questionable"]
Relevance = Literal["high", "partial", "none"]
SourceType = Literal["official", "academic", "analyst", "media", "company", "blog", "other"]
Confidence = Literal["high", "medium", "low", "insufficient"]
Depth = Literal["quick", "standard", "deep"]


# Строка, которая не может быть пустой или состоять из пробелов.
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class ResearchOptions(BaseModel):
    """Что ввёл пользователь. С этими же значениями исследование можно повторить."""

    topic: str
    depth: Depth = "standard"
    geography: str | None = None  # None = пусть решит планировщик
    period: str | None = None


class Scope(BaseModel):
    """Рамки исследования."""

    geography: Text
    time_period: Text
    industry: Text


class ResearchQuestion(BaseModel):
    id: Text  # Q1, Q2...
    direction: Text  # направление исследования: «Спрос», «Регулирование»
    text: Text


class SearchQuery(BaseModel):
    question_id: Text
    query: Text
    domains: list[Text] = []  # искать только на этих сайтах; пусто = по всему интернету


class KeyMetric(BaseModel):
    """Гипотеза и данные, которые её подтвердят или опровергнут."""

    hypothesis: Text
    metric: Text


class ResearchPlan(BaseModel):
    """План исследования. Пустые поля и неверные номера отклоняются при создании."""

    research_topic: Text
    scope: Scope
    research_questions: list[ResearchQuestion] = Field(min_length=1, max_length=10)
    search_queries: list[SearchQuery] = Field(min_length=1, max_length=12)
    preferred_source_types: list[Text] = Field(min_length=1)
    key_metrics: list[KeyMetric] = Field(min_length=1)
    potential_biases: list[Text] = Field(min_length=1)

    @model_validator(mode="after")
    def _check_numbers(self) -> Self:
        ids = [question.id for question in self.research_questions]
        if len(set(ids)) != len(ids):
            raise ValueError("номера вопросов повторяются")
        if any(query.question_id not in ids for query in self.search_queries):
            raise ValueError("поисковый запрос ссылается на несуществующий вопрос")
        return self


class SearchResult(BaseModel):
    """Одна найденная страница, ещё не отобранная для исследования."""

    url: str
    site: str  # домен из адреса: названия сайта Tavily не сообщает
    title: str
    snippet: str
    # Дата по оценке Tavily: публикация или последнее обновление. None = неизвестна.
    published_date: str | None = None
    retrieved_at: datetime  # когда ответ получен на самом деле, даже если он из кеша
    question_ids: list[str] = []  # для каких вопросов нашлась страница
    text: str | None = None  # начало страницы; удаётся получить не всегда


class SearchReport(BaseModel):
    """Итог поиска по всем запросам."""

    searched_at: datetime
    results: list[SearchResult]
    queries_total: int
    queries_from_cache: int
    queries_failed: int
    credits_used: int
    max_cost_usd: float  # 0, пока действует бесплатный лимит Tavily; иначе эта сумма
    warnings: list[str]  # чего не хватает: мало страниц, нет ответов на вопрос


class PageText(BaseModel):
    text: str
    retrieved_at: datetime


class SourceQuality(BaseModel):
    """Признаки качества. Автор, издатель и доказательство найдены в тексте страницы."""

    source_type: SourceType
    is_primary: bool
    publisher: str | None
    publisher_reputation: Reputation
    author: str | None
    evidence_quote: str | None
    commercial_interest: bool
    relevance: Relevance


class Source(BaseModel):
    id: str  # S1, S2...
    url: str
    site: str
    title: str
    text: str
    accessed_at: datetime
    truncated: bool = False  # страница прочитана не полностью
    published_date: str | None = None  # None = «дата неизвестна», не угадываем
    quality: SourceQuality | None = None
    reliability: Reliability | None = None  # None = не оценено
    reliability_reason: str = ""
    # Дословные цитаты со страницы: как получены данные и что о них оговаривают авторы.
    methodology_quote: str | None = None
    limitation_quotes: list[str] = []


class Claim(BaseModel):
    """Утверждение из источника вместе с дословной цитатой."""

    id: str  # C1, C2...
    source_id: str
    question_id: str
    statement: str
    quote: str
    type: ClaimType
    data_period: str | None = None
    # Чей это результат на самом деле, если источник лишь пересказывает.
    original_source: str | None = None
    # Показатели, даты и организации, дословно найденные в цитате.
    figures: list[str] = []
    dates: list[str] = []
    organizations: list[str] = []
    quote_verified: bool = False  # меняет только код после поиска цитаты в тексте
    numbers_verified: bool = False  # все числа утверждения есть в цитате


class Evidence(BaseModel):
    """Всё собранное до анализа."""

    sources: list[Source]
    claims: list[Claim]  # цитата найдена в источнике
    rejected_claims: list[Claim]  # цитата не найдена, в отчёт не идут


class SourceRef(BaseModel):
    """Ссылка на источник. Все поля подставляет код из базы исследования."""

    source_id: str
    claim_id: str
    url: str
    quote: str
    reliability: Reliability | None
    read_fully: bool  # False = доступна была только часть страницы


class EvidenceItem(BaseModel):
    """Утверждение и всё, что источники говорят за и против него."""

    id: str  # E1, E2... для найденных утверждений, H1, H2... для гипотез плана
    question_id: str | None  # у гипотезы нет одного вопроса
    claim: str
    claim_type: Literal["fact", "forecast", "opinion"]
    supporting_sources: list[SourceRef]
    contradicting_sources: list[SourceRef]
    evidence_strength: Confidence
    explanation: str


class SourceRelation(BaseModel):
    """Два источника согласны или расходятся в утверждениях с номерами evidence_ids."""

    source_ids: tuple[str, str]
    kind: Literal["agree", "contradict"]
    independent: bool  # False = одни и те же исходные данные
    evidence_ids: list[str]


class SourceDifference(BaseModel):
    """Числа различаются, потому что измерено разное или по-разному."""

    evidence_id: str
    source_ids: tuple[str, str]
    kind: DifferenceKind


class OutdatedClaim(BaseModel):
    claim_id: str
    source_id: str
    year: int | None  # None = неизвестно, но срок прогноза уже прошёл


class EvidenceAnalysis(BaseModel):
    evidence_map: list[EvidenceItem]
    relations: list[SourceRelation]
    differences: list[SourceDifference]
    outdated: list[OutdatedClaim]
    gaps: list[str]  # на что источники не ответили
    limitations: list[str]  # что важно знать о самом анализе


class ReportStatement(BaseModel):
    """Один вывод отчёта. Источники, уровень и пометки подставляет код."""

    text: str
    kind: StatementKind
    evidence_ids: list[str]
    source_ids: list[str]
    contradicting_ids: list[str]  # источники, которые спорят с этими доказательствами
    strength: Confidence


class RemovedStatement(BaseModel):
    """Вывод модели, не прошедший проверку. В тексте отчёта его нет."""

    text: str
    reason: str
    evidence_ids: list[str] = []


class RunInfo(BaseModel):
    """Как проходило исследование: параметры, время, расходы, предупреждения."""

    options: ResearchOptions
    seconds: float
    cost_usd: float
    tavily_credits: int
    warnings: list[str]


class Report(BaseModel):
    plan: ResearchPlan
    created_at: datetime
    summary: list[ReportStatement]
    key_findings: list[ReportStatement]
    overview: list[ReportStatement]
    outlook: list[ReportStatement]
    conclusions: list[ReportStatement]
    analysis: EvidenceAnalysis
    claims: list[Claim]
    sources: list[Source]
    removed: list[RemovedStatement] = []
    verified: bool = False  # True только после `verify_findings`
    notice: str | None = None  # предупреждение на первой странице
    run: RunInfo | None = None  # None у отчётов, созданных из терминала
