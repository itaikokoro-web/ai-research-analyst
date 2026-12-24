"""Исследование из терминала: от темы до отчёта в Markdown и PDF.

python -m scripts.run_research "Тема"                 спросит подтверждение плана
python -m scripts.run_research "Тема" --yes           без подтверждения
python -m scripts.run_research "Тема" --plan-only     только план в JSON
python -m scripts.run_research "Тема" --search-only   план, поиск и оценка источников
python -m scripts.run_research --from-search ФАЙЛ     продолжить с готового поиска
python -m scripts.run_research --from-run ФАЙЛ        только отчёт по готовому исследованию

Тратит деньги Claude API и до 15 кредитов Tavily. Поиск сохраняется в data/searches/,
данные исследования — в data/runs/, отчёт — в data/reports/.
"""

import argparse
import sys
import time
from dataclasses import asdict
from pathlib import Path

from research.clients.llm import LLMClient
from research.config import Settings, load_settings
from research.errors import ResearchError, TopicError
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
from research.steps.evidence import analyze_evidence
from research.steps.report import build_report
from research.steps.verify import verify_findings
from research.storage import REPORTS_FOLDER, load_run, save_report, save_run

LEVEL_NAMES = {"high": "высокая", "medium": "средняя", "low": "низкая", None: "не оценена"}
TYPE_NAMES = {"fact": "факт", "estimate": "оценка", "forecast": "прогноз", "opinion": "мнение"}


def print_plan(plan: ResearchPlan) -> None:
    scope = plan.scope
    print(f"\nТема: {plan.research_topic}")
    print(f"География: {scope.geography}\nПериод: {scope.time_period}\nОтрасль: {scope.industry}\n")
    for question in plan.research_questions:
        print(f"{question.id}. [{question.direction}] {question.text}")
        for item in plan.search_queries:
            if item.question_id == question.id:
                where = f" (только на {', '.join(item.domains)})" if item.domains else ""
                print(f"    поиск: {item.query}{where}")
    print("\nГипотезы и данные для проверки:")
    for item in plan.key_metrics:
        print(f"  - {item.hypothesis}\n    данные: {item.metric}")
    print("\nКакие источники искать:")
    for name in plan.preferred_source_types:
        print(f"  - {name}")
    print("\nВозможные искажения:")
    for bias in plan.potential_biases:
        print(f"  - {bias}")


def print_sources(found: SearchReport, sources: list[Source]) -> None:
    print(f"\nНайдено страниц: {len(found.results)}, отобрано источников: {len(sources)}")
    for source in sources:
        cut = " (страница прочитана не полностью)" if source.truncated else ""
        print(f"\n{source.id}. {source.title}{cut}")
        # Точной даты Tavily не обещает, поэтому называем её оценкой.
        date = f"дата по оценке Tavily: {source.published_date}"
        print(f"    {source.site}, {date if source.published_date else 'дата неизвестна'}")
        print(f"    {source.url}")
        print(f"    Надёжность {LEVEL_NAMES[source.reliability]}. {source.reliability_reason}")
    for warning in found.warnings:
        print(f"\nВНИМАНИЕ: {warning}")


def print_evidence(plan: ResearchPlan, evidence: Evidence) -> None:
    sources = {source.id: source for source in evidence.sources}
    for question in plan.research_questions:
        print(f"\n=== {question.id}. {question.text}")
        claims = [claim for claim in evidence.claims if claim.question_id == question.id]
        if not claims:
            print("Недостаточно данных: подтверждённых утверждений нет.")
        for claim in claims:
            source = sources[claim.source_id]
            notes = [TYPE_NAMES[claim.type], claim.data_period or "период не указан"]
            if claim.original_source:
                notes.append(f"данные: {claim.original_source}")
            if not claim.numbers_verified:
                notes.append("ВНИМАНИЕ: числа нет в цитате")
            print(f"\n[{claim.id}] {claim.statement} ({'; '.join(notes)})")
            print(f"    «{claim.quote}»")
            print(f"    {source.id}, надёжность {LEVEL_NAMES[source.reliability]}: {source.url}")


def print_analysis(analysis: EvidenceAnalysis) -> None:
    print("\n\n##### Доказательства")
    for item in analysis.evidence_map:
        kind = "гипотеза" if item.question_id is None else item.question_id
        print(f"\n[{item.id}, {kind}, {TYPE_NAMES[item.claim_type]}] {item.claim}")
        print(f"    {item.explanation}")
        for sign, refs in (("+", item.supporting_sources), ("-", item.contradicting_sources)):
            for ref in refs:
                print(f"    {sign} {ref.source_id}/{ref.claim_id} {ref.url}")
    for title, lines in (("Пробелы", analysis.gaps), ("Ограничения", analysis.limitations)):
        if lines:
            print(f"\n{title}:")
            for line in lines:
                print(f"  - {line}")


def write_report(
    plan: ResearchPlan, evidence: Evidence, analysis: EvidenceAnalysis,
    settings: Settings, llm: LLMClient,
) -> None:
    """Написать отчёт, проверить выводы и сохранить всё в data/reports/."""
    report = build_report(
        plan, analysis, evidence.claims, evidence.sources, llm, settings.analysis_model
    )
    report = verify_findings(report, llm, settings.analysis_model)
    report_id = save_report(report)
    print(f"\nСнято при проверке выводов: {len(report.removed)}")
    for extension in ("md", "pdf"):
        path = REPORTS_FOLDER / f"{report_id}.{extension}"
        print(f"Отчёт: {path}" if path.exists() else "PDF не создан, причина в logs/app.log")


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Исследование из терминала")
    parser.add_argument("topic", nargs="?", help="тема в кавычках")
    parser.add_argument("--yes", action="store_true", help="не спрашивать подтверждение плана")
    parser.add_argument("--plan-only", action="store_true", help="вывести план в JSON и выйти")
    parser.add_argument("--search-only", action="store_true", help="остановиться после источников")
    parser.add_argument("--from-search", type=Path, metavar="ФАЙЛ", help="сохранённый поиск")
    parser.add_argument("--from-run", type=Path, metavar="ФАЙЛ", help="готовое исследование")
    args = parser.parse_args()
    if sum(map(bool, (args.topic, args.from_search, args.from_run))) != 1:
        parser.error("укажите что-то одно: тему, --from-search или --from-run")
    return args


def plan_is_approved() -> bool:
    answer = input("\nНачать исследование? (да/нет): ")
    return answer.strip().lower() in ("да", "д", "yes", "y")


def main() -> int:
    """Вернуть 0 при успехе, 1 при ошибке или отказе от плана."""
    # Чтобы русский текст не ломался при выводе в файл на Windows.
    sys.stdout.reconfigure(encoding="utf-8")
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
        # Без ключа Tavily остановимся до платного запроса.
        engine = None if args.plan_only else SearchEngine.from_settings(settings)

        started = time.perf_counter()
        if args.from_search:
            saved = load_search(args.from_search)
            plan, found = saved.plan, saved.search
        else:
            plan, found = prepare_plan(ResearchOptions(topic=args.topic), settings, llm), None
        if args.plan_only:
            print(plan.model_dump_json(indent=2))
            return 0
        seconds = time.perf_counter() - started
        print_plan(plan)
        if not (args.yes or found or plan_is_approved()):
            print("Остановлено. Платным был только план.")
            return 1

        # Время, пока пользователь читал план, в замер не входит.
        started = time.perf_counter()
        if found is None:
            found = engine.search(plan.search_queries)
            # Сохраняем сразу: при сбое дальше поиск не придётся повторять.
            print(f"\nПоиск сохранён: {save_search(plan, found)}")
        sources = find_sources(plan, settings, llm, engine, found)
        print_sources(found, sources)
        if not args.search_only:
            evidence = collect_evidence(plan, sources, settings, llm)
            print_evidence(plan, evidence)
            analysis = analyze_evidence(
                evidence.claims, evidence.sources, plan, llm, settings.analysis_model
            )
            print_analysis(analysis)
            stats = {
                "seconds": round(seconds + time.perf_counter() - started, 1),
                "cost_usd": llm.total_cost_usd,
                "tavily_credits": engine.credits_used,
                "calls": [asdict(call) for call in llm.calls],
            }
            total = len(evidence.claims) + len(evidence.rejected_claims)
            print(f"\nУтверждений с найденной цитатой: {len(evidence.claims)} из {total}")
            # Сохраняем до отчёта: при сбое его можно повторить через --from-run.
            print(f"Сохранено: {save_run(plan, evidence, analysis, stats)}")
            write_report(plan, evidence, analysis, settings, llm)
        seconds += time.perf_counter() - started
    except ResearchError as error:
        print(f"Ошибка: {error}")
        if isinstance(error, TopicError):
            print("Например:")
            for suggestion in error.suggestions:
                print(f"  - {suggestion}")
        if llm:
            print(f"Потрачено: ${llm.total_cost_usd:.4f}")
        return 1

    print(f"\nВремя: {seconds:.0f} с. Claude: ${llm.total_cost_usd:.4f}. "
          f"Tavily: {engine.credits_used} кредитов")
    return 0


if __name__ == "__main__":
    sys.exit(main())
