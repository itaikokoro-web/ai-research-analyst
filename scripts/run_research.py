"""Research from the terminal: from a topic to a report in Markdown and PDF.

python -m scripts.run_research "Topic"                asks to confirm the plan
python -m scripts.run_research "Topic" --yes          no confirmation
python -m scripts.run_research "Topic" --plan-only    only the plan as JSON
python -m scripts.run_research "Topic" --search-only  plan, search and source rating
python -m scripts.run_research --from-search FILE     continue from a saved search
python -m scripts.run_research --from-run FILE        only the report from finished research

Spends Claude API money and up to 15 Tavily credits. The search is saved in data/searches/,
the research data in data/runs/ and the report in data/reports/.
"""

import argparse
import sys
import time
from dataclasses import asdict
from pathlib import Path

from dotenv import load_dotenv

from research.clients.llm import LLMClient
from research.config import PROJECT_ROOT, Settings, load_settings
from research.errors import ResearchError, TopicError
from research.i18n import Texts, default_language
from research.logging_setup import setup_logging
from research.pipeline import collect_evidence, find_sources, prepare_plan
from research.schemas import (
    Evidence,
    EvidenceAnalysis,
    ResearchOptions,
    ResearchPlan,
    SearchReport,
    Source,
)
from research.search_engine import SearchEngine, load_search, save_search
from research.steps.evidence import analyze_evidence, recheck_unconfirmed
from research.steps.report import build_report
from research.steps.verify import verify_findings
from research.storage import REPORTS_FOLDER, load_run, save_report, save_run

LEVEL_NAMES = {"high": "высокая", "medium": "средняя", "low": "низкая", None: "не оценена"}
TYPE_NAMES = {"fact": "факт", "estimate": "оценка", "forecast": "прогноз", "opinion": "мнение"}


def t(text: str, **values) -> str:
    """Text in the language set by APP_LANGUAGE."""
    return Texts()(text, **values)


def print_plan(plan: ResearchPlan) -> None:
    scope = plan.scope
    print(f"\n{t('Тема')}: {plan.research_topic}")
    print(Texts().assumption(
        f"{t('География')}: {scope.geography}\n{t('Период')}: {scope.time_period}\n"
        f"{t('Отрасль')}: {scope.industry}\n"))
    for question in plan.research_questions:
        print(f"{question.id}. [{question.direction}] {question.text}")
        for item in plan.search_queries:
            if item.question_id == question.id:
                where = t(" (только на {sites})", sites=", ".join(item.domains)) if item.domains else ""
                print(f"    {t('поиск')}: {item.query}{where}")
    print("\n" + t("Гипотезы и данные для проверки:"))
    for item in plan.key_metrics:
        print(f"  - {item.hypothesis}\n    {t('данные')}: {item.metric}")
    print("\n" + t("Какие источники искать:"))
    for name in plan.preferred_source_types:
        print(f"  - {name}")
    print("\n" + t("Возможные искажения:"))
    for bias in plan.potential_biases:
        print(f"  - {bias}")


def print_sources(found: SearchReport, sources: list[Source]) -> None:
    print("\n" + t("Найдено страниц: {found}, отобрано источников: {selected}",
                   found=len(found.results), selected=len(sources)))
    for source in sources:
        cut = t(" (страница прочитана не полностью)") if source.truncated else ""
        print(f"\n{source.id}. {source.title}{cut}")
        # Tavily does not promise an exact date, so we call it an estimate.
        date = t("дата по оценке Tavily: {date}", date=source.published_date)
        print(f"    {source.site}, {date if source.published_date else t('дата неизвестна')}")
        print(f"    {source.url}")
        level = t(LEVEL_NAMES[source.reliability])
        print(f"    {t('Надёжность')}: {level}. {Texts().reasons(source.reliability_reason)}")
    for warning in found.warnings:
        print(f"\n{t('ВНИМАНИЕ')}: {Texts().note(warning)}")


def print_evidence(plan: ResearchPlan, evidence: Evidence) -> None:
    sources = {source.id: source for source in evidence.sources}
    for question in plan.research_questions:
        print(f"\n=== {question.id}. {question.text}")
        claims = [claim for claim in evidence.claims if claim.question_id == question.id]
        if not claims:
            print(t("Недостаточно данных: подтверждённых утверждений нет."))
        for claim in claims:
            source = sources[claim.source_id]
            notes = [t(TYPE_NAMES[claim.type]), claim.data_period or t("период не указан")]
            if claim.original_source:
                notes.append(f"{t('данные')}: {claim.original_source}")
            if not claim.numbers_verified:
                notes.append(t("ВНИМАНИЕ: числа нет в цитате"))
            print(f"\n[{claim.id}] {claim.statement} ({'; '.join(notes)})")
            print(f"    {Texts().quote(claim.quote)}")
            print(f"    {source.id}, {t('надёжность')}: {t(LEVEL_NAMES[source.reliability])}. {source.url}")


def print_analysis(analysis: EvidenceAnalysis) -> None:
    print("\n\n##### " + t("Доказательства"))
    for item in analysis.evidence_map:
        kind = t("гипотеза") if item.question_id is None else item.question_id
        print(f"\n[{item.id}, {kind}, {t(TYPE_NAMES[item.claim_type])}] {Texts().note(item.claim)}")
        print(f"    {Texts().note(item.explanation)}")
        for sign, refs in (("+", item.supporting_sources), ("-", item.contradicting_sources)):
            for ref in refs:
                print(f"    {sign} {ref.source_id}/{ref.claim_id} {ref.url}")
    for title, lines in (("Пробелы", analysis.gaps), ("Ограничения", analysis.limitations)):
        if lines:
            print(f"\n{t(title)}:")
            for line in lines:
                print(f"  - {Texts().note(line)}")


def write_report(
    plan: ResearchPlan, evidence: Evidence, analysis: EvidenceAnalysis,
    settings: Settings, llm: LLMClient,
) -> None:
    """Write the report, check the conclusions and save everything in data/reports/."""
    report = build_report(
        plan, analysis, evidence.claims, evidence.sources, llm, settings.analysis_model
    )
    report = verify_findings(report, llm, settings.analysis_model)
    report_id = save_report(report)
    print("\n" + t("Снято при проверке выводов: {number}", number=len(report.removed)))
    for extension in ("md", "pdf"):
        path = REPORTS_FOLDER / f"{report_id}.{extension}"
        print(f"{t('Отчёт')}: {path}" if path.exists()
              else t("PDF не создан, причина в logs/app.log"))


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=t("Исследование из терминала"))
    parser.add_argument("topic", nargs="?", help=t("тема в кавычках"))
    parser.add_argument("--yes", action="store_true", help=t("не спрашивать подтверждение плана"))
    parser.add_argument("--plan-only", action="store_true", help=t("вывести план в JSON и выйти"))
    parser.add_argument("--search-only", action="store_true", help=t("остановиться после источников"))
    parser.add_argument("--from-search", type=Path, metavar=t("ФАЙЛ"),
                        help=t("сохранённый поиск"))
    parser.add_argument("--from-run", type=Path, metavar=t("ФАЙЛ"),
                        help=t("готовое исследование"))
    args = parser.parse_args()
    if sum(map(bool, (args.topic, args.from_search, args.from_run))) != 1:
        parser.error(t("укажите что-то одно: тему, --from-search или --from-run"))
    return args


def plan_is_approved() -> bool:
    answer = input("\n" + t("Начать исследование? (да/нет): "))
    return answer.strip().lower() in ("да", "д", "так", "т", "yes", "y")


def main() -> int:
    """Return 0 on success, 1 on an error or a rejected plan."""
    # Keeps Cyrillic text intact when output goes to a file on Windows.
    sys.stdout.reconfigure(encoding="utf-8")
    load_dotenv(PROJECT_ROOT / ".env")  # the language is needed before other settings
    args = parse_arguments()

    llm = None
    try:
        settings = load_settings()
        setup_logging(settings.log_level)
        llm = LLMClient(settings)
        if args.from_run:
            write_report(*load_run(args.from_run), settings, llm)
            print(f"Claude: ${llm.total_cost_usd:.4f}")
            return 0
        # Without a Tavily key, stop before a paid request.
        engine = None if args.plan_only else SearchEngine.from_settings(settings)

        started = time.perf_counter()
        if args.from_search:
            saved = load_search(args.from_search)
            plan, found = saved.plan, saved.search
        else:
            plan, found = prepare_plan(ResearchOptions(
                topic=args.topic, language=default_language()), settings, llm), None
        if args.plan_only:
            print(plan.model_dump_json(indent=2))
            return 0
        seconds = time.perf_counter() - started
        print_plan(plan)
        if not (args.yes or found or plan_is_approved()):
            print(t("Остановлено. Платным был только план."))
            return 1

        # Time the user spent reading the plan is not measured.
        started = time.perf_counter()
        if found is None:
            found = engine.search(plan.search_queries)
            # Save at once: after a later failure the search will not have to be repeated.
            print(f"\n{t('Поиск сохранён')}: {save_search(plan, found)}")
        sources = find_sources(plan, settings, llm, engine, found)
        print_sources(found, sources)
        if not args.search_only:
            evidence = collect_evidence(plan, sources, settings, llm)
            print_evidence(plan, evidence)
            analysis = analyze_evidence(
                evidence.claims, evidence.sources, plan, llm, settings.analysis_model
            )
            analysis = recheck_unconfirmed(
                analysis, evidence.claims, evidence.sources, plan, llm, settings.analysis_model
            )
            print_analysis(analysis)
            stats = {
                "seconds": round(seconds + time.perf_counter() - started, 1),
                "cost_usd": llm.total_cost_usd,
                "tavily_credits": engine.credits_used,
                "calls": [asdict(call) for call in llm.calls],
            }
            total = len(evidence.claims) + len(evidence.rejected_claims)
            print("\n" + t("Утверждений с найденной цитатой: {found} из {number}",
                           found=len(evidence.claims), number=total))
            # Save before the report: after a failure it can be repeated with --from-run.
            print(f"{t('Сохранено')}: {save_run(plan, evidence, analysis, stats)}")
            write_report(plan, evidence, analysis, settings, llm)
        seconds += time.perf_counter() - started
    except ResearchError as error:
        print(f"{t('Ошибка')}: {Texts().note(str(error))}")
        if isinstance(error, TopicError):
            print(t("Например:"))
            for suggestion in error.suggestions:
                print(f"  - {suggestion}")
        if llm:
            print(f"{t('Потрачено')}: ${llm.total_cost_usd:.4f}")
        return 1

    print("\n" + t("Время: {seconds} с. Claude: ${cost}. Tavily: {credits} кредитов",
                   seconds=f"{seconds:.0f}", cost=f"{llm.total_cost_usd:.4f}",
                   credits=engine.credits_used))
    return 0


if __name__ == "__main__":
    sys.exit(main())
