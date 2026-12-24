"""Data formats that steps pass to each other.

Records refer to each other by number: evidence (E1) → claim (C12) → source (S4).
This chain is what makes a report verifiable.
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
ClaimBasis = Literal["document", "study", "measurement", "retelling", "opinion"]
Confidence = Literal["high", "medium", "low", "insufficient"]
Depth = Literal["quick", "standard", "deep"]


# A string that cannot be empty or consist of spaces.
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class ResearchOptions(BaseModel):
    """What the user entered. The same values can be used to repeat the research."""

    topic: str
    depth: Depth = "standard"
    geography: str | None = None  # None = let the planner decide
    period: str | None = None
    language: str | None = None  # of the answer: en, uk or ru; None = as in the topic


class Scope(BaseModel):
    """Рамки исследования."""

    geography: Text
    time_period: Text
    industry: Text


class ResearchQuestion(BaseModel):
    id: Text  # Q1, Q2...
    direction: Text  # research area: "Demand", "Regulation"
    text: Text


class SearchQuery(BaseModel):
    question_id: Text
    query: Text
    domains: list[Text] = []  # search only on these sites; empty = the whole web


class KeyMetric(BaseModel):
    """Гипотеза и данные, которые её подтвердят или опровергнут."""

    hypothesis: Text
    metric: Text


class ResearchPlan(BaseModel):
    """Research plan. Empty fields and wrong numbers are rejected on creation."""

    research_topic: Text
    scope: Scope
    research_questions: list[ResearchQuestion] = Field(min_length=1, max_length=10)
    search_queries: list[SearchQuery] = Field(min_length=1, max_length=12)
    preferred_source_types: list[Text] = Field(min_length=1)
    key_metrics: list[KeyMetric] = Field(min_length=1)
    potential_biases: list[Text] = Field(min_length=1)
    # Language of the answer. None = as in the topic, and then the field is not saved.
    language: str | None = Field(default=None, exclude_if=lambda value: value is None)

    @model_validator(mode="after")
    def _check_numbers(self) -> Self:
        ids = [question.id for question in self.research_questions]
        if len(set(ids)) != len(ids):
            raise ValueError("номера вопросов повторяются")
        if any(query.question_id not in ids for query in self.search_queries):
            raise ValueError("поисковый запрос ссылается на несуществующий вопрос")
        return self


class SearchResult(BaseModel):
    """One page found, not yet selected for the research."""

    url: str
    site: str  # domain from the address: Tavily does not give the site's name
    title: str
    snippet: str
    # Date as estimated by Tavily: publication or last update. None = unknown.
    published_date: str | None = None
    retrieved_at: datetime  # when the answer was really received, even if it came from the cache
    question_ids: list[str] = []  # which questions the page was found for
    text: str | None = None  # beginning of the page; not always available


class SearchReport(BaseModel):
    """Outcome of the search over all queries."""

    searched_at: datetime
    results: list[SearchResult]
    queries_total: int
    queries_from_cache: int
    queries_failed: int
    credits_used: int
    max_cost_usd: float  # 0 while Tavily's free limit lasts; after that, this amount
    warnings: list[str]  # what is missing: too few pages, no answers to a question


class PageText(BaseModel):
    text: str
    retrieved_at: datetime


class SourceQuality(BaseModel):
    """Quality signs. The author, publisher and evidence were found in the page text."""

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
    truncated: bool = False  # the page was not read in full
    published_date: str | None = None  # None = "date unknown", we do not guess
    quality: SourceQuality | None = None
    reliability: Reliability | None = None  # None = not rated
    reliability_reason: str = ""
    # Verbatim quotes from the page: how the data was obtained and what its authors caution about.
    methodology_quote: str | None = None
    limitation_quotes: list[str] = []


class Claim(BaseModel):
    """A claim from a source with its verbatim quote."""

    id: str  # C1, C2...
    source_id: str
    question_id: str
    statement: str
    quote: str
    type: ClaimType
    data_period: str | None = None
    # Whose result it really is, if the source only retells it.
    original_source: str | None = None
    # Metrics, dates and organisations found word for word in the quote.
    figures: list[str] = []
    dates: list[str] = []
    organizations: list[str] = []
    quote_verified: bool = False  # changed only by code, after the quote is found in the text
    numbers_verified: bool = False  # every number of the claim is in the quote or next to it
    # Result of checking the quote with the text around it. None = not checked.
    context_verified: bool | None = None
    context_note: str | None = None  # a caveat from the page that the claim leaves out
    basis: ClaimBasis | None = None  # what the claim rests on: a document, a study…


class Evidence(BaseModel):
    """Everything collected before the analysis."""

    sources: list[Source]
    claims: list[Claim]  # the quote was found in the source
    # no such quote or it is out of context: these do not reach the report
    rejected_claims: list[Claim]


class SourceRef(BaseModel):
    """Reference to a source. Code fills in every field from the research data."""

    source_id: str
    claim_id: str
    url: str
    quote: str
    reliability: Reliability | None
    read_fully: bool  # False = only part of the page was available


class EvidenceItem(BaseModel):
    """A statement and everything the sources say for and against it."""

    id: str  # E1, E2... for claims found, H1, H2... for the plan's hypotheses
    question_id: str | None  # a hypothesis has no single question
    claim: str
    claim_type: Literal["fact", "forecast", "opinion"]
    supporting_sources: list[SourceRef]
    contradicting_sources: list[SourceRef]
    evidence_strength: Confidence
    explanation: str
    # The statement follows only from several quotes together, not from each one alone.
    joint: bool = False
    # Data on the subject that confirms the statement only in part.
    partial_sources: list[SourceRef] = []


class SourceRelation(BaseModel):
    """Two sources agree or disagree in the claims numbered evidence_ids."""

    source_ids: tuple[str, str]
    kind: Literal["agree", "contradict"]
    independent: bool  # False = the same original data
    evidence_ids: list[str]


class SourceDifference(BaseModel):
    """Numbers differ because different things were measured, or in different ways."""

    evidence_id: str
    source_ids: tuple[str, str]
    kind: DifferenceKind


class OutdatedClaim(BaseModel):
    claim_id: str
    source_id: str
    year: int | None  # None = unknown, but the forecast date has passed


class EvidenceAnalysis(BaseModel):
    evidence_map: list[EvidenceItem]
    relations: list[SourceRelation]
    differences: list[SourceDifference]
    outdated: list[OutdatedClaim]
    gaps: list[str]  # what the sources did not answer
    limitations: list[str]  # what matters about the analysis itself
    same_origin: list[list[str]] = []  # groups of claims that share original data


class ReportStatement(BaseModel):
    """One conclusion of the report. Code fills in sources, level and notes."""

    text: str
    kind: StatementKind
    evidence_ids: list[str]
    source_ids: list[str]
    contradicting_ids: list[str]  # sources that disagree with this evidence
    strength: Confidence


class RemovedStatement(BaseModel):
    """A model's conclusion that failed the check. It is not in the report text."""

    text: str
    reason: str
    evidence_ids: list[str] = []


class ConsistencyIssue(BaseModel):
    """The report said "no data" although the collected data has it. The place was corrected."""

    text: str  # what was said
    claim_ids: list[str]  # claims that contradict it
    found_by: Literal["code", "model"]


class RunInfo(BaseModel):
    """How the research went: options, time, cost, warnings."""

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
    consistency_issues: list[ConsistencyIssue] = []
    verified: bool = False  # True only after `verify_findings`
    notice: str | None = None  # warning on the first page
    run: RunInfo | None = None  # None for reports created from the terminal
