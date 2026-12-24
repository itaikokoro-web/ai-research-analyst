"""The pipeline: the order in which research steps run.

The plan is separate from the rest because the user may check it before the search:
plan = prepare_plan(...)   ->   check   ->   run_research(plan, ...)
"""

import logging

from research.clients.llm import LLMClient
from research.config import Settings
from research.options import DEPTHS, DepthLimits, check_options
from research.progress import Progress
from research.schemas import (
    Evidence,
    Report,
    ResearchOptions,
    ResearchPlan,
    SearchReport,
    Source,
)
from research.search_engine import SearchEngine
from research.steps.assess import assess_sources
from research.steps.context import check_context
from research.steps.evidence import analyze_evidence, recheck_unconfirmed
from research.steps.extract import extract_claims
from research.steps.plan import create_plan
from research.steps.report import build_report
from research.steps.sources import collect_sources
from research.steps.verify import verify_findings, verify_quotes
from research.storage import save_run

logger = logging.getLogger(__name__)

MIN_SOURCES = 5  # with fewer, warn the user


def prepare_plan(options: ResearchOptions, settings: Settings, llm: LLMClient) -> ResearchPlan:
    """Check the input and propose a research plan."""
    options = check_options(options)
    logger.info("Планирование исследования")
    return create_plan(
        options.topic, llm, settings.analysis_model,
        DEPTHS[options.depth], options.geography, options.period, options.language,
    )


def find_sources(
    plan: ResearchPlan,
    settings: Settings,
    llm: LLMClient,
    engine: SearchEngine,
    found: SearchReport | None = None,
    progress: Progress | None = None,
    limits: DepthLimits = DEPTHS["standard"],
) -> list[Source]:
    """Find sources and rate their quality.

    `found` holds the results of an earlier search: with them no new search is made.
    """
    progress = progress or Progress()
    progress.start("search")
    if found is None:
        found = engine.search(plan.search_queries, max_results=limits.max_results)
    progress.pages_found = len(found.results)
    progress.warn(*found.warnings)
    sources = collect_sources(found, engine, limits.max_sources)
    progress.sources = len(sources)
    if len(sources) < MIN_SOURCES:
        progress.warn(f"Отобрано мало источников: {len(sources)}. Выводы будут ненадёжными.")
    progress.start("assess")
    logger.info("Источников отобрано: %d", len(sources))
    return assess_sources(sources, plan, llm, settings.extraction_model)


def collect_evidence(
    plan: ResearchPlan, sources: list[Source], settings: Settings, llm: LLMClient
) -> Evidence:
    """Extract claims with verified quotes from the sources."""
    extracted, sources = extract_claims(sources, plan, llm, settings.extraction_model)
    claims = verify_quotes(extracted, sources)
    logger.info("Утверждений с подтверждённой цитатой: %d из %d", len(claims), len(extracted))
    claims, misleading = check_context(
        claims, sources, llm, settings.extraction_model, plan.language
    )

    verified_ids = {claim.id for claim in [*claims, *misleading]}
    rejected = [claim for claim in extracted if claim.id not in verified_ids]
    return Evidence(sources=sources, claims=claims, rejected_claims=[*rejected, *misleading])


def run_research(
    plan: ResearchPlan,
    settings: Settings,
    llm: LLMClient,
    engine: SearchEngine,
    progress: Progress | None = None,
    limits: DepthLimits = DEPTHS["standard"],
) -> Report:
    """Carry out research by an approved plan."""
    # The cheap model does the bulk work, the strong one does the analysis.
    main_model = settings.analysis_model
    progress = progress or Progress()

    sources = find_sources(plan, settings, llm, engine, progress=progress, limits=limits)
    progress.start("extract")
    evidence = collect_evidence(plan, sources, settings, llm)
    claims, sources = evidence.claims, evidence.sources
    progress.claims = len(claims)
    if unread := sum(claim.context_verified is None for claim in claims):
        progress.warn(f"Не удалось сверить с соседним текстом страницы цитат: {unread}. "
                      "Эти данные считаются слабыми.")
    answered = {claim.question_id for claim in claims}
    if missing := [q.direction for q in plan.research_questions if q.id not in answered]:
        progress.warn(f"Нет подтверждённых утверждений по направлениям: {', '.join(missing)}.")

    progress.start("evidence")
    analysis = analyze_evidence(claims, sources, plan, llm, main_model)
    # "Not confirmed" is a conclusion too and must be checked against all collected data.
    analysis = recheck_unconfirmed(analysis, claims, sources, plan, llm, main_model)
    if misleading := [c for c in evidence.rejected_claims if c.context_verified is False]:
        analysis.limitations.append(
            f"Отброшено утверждений, вырванных из контекста страницы: {len(misleading)}."
        )
    progress.evidence = len(analysis.evidence_map)
    # Before the report: after a failure it can be rebuilt without a new search and analysis.
    try:
        save_run(plan, evidence, analysis, {"cost_usd": llm.total_cost_usd})
    except OSError as error:
        # A backup copy is not worth losing work that is already paid for.
        logger.error("Промежуточные данные не записаны на диск: %s", error)

    progress.start("report")
    report = build_report(plan, analysis, claims, sources, llm, main_model)
    progress.start("verify")
    report = verify_findings(report, llm, main_model)
    logger.info("Исследование завершено, расходы $%.4f", llm.total_cost_usd)
    return report
