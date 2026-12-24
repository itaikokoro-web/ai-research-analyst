"""Сохранение исследований в папку data/ и чтение истории.

Пока это файлы JSON. На этапе 3 их заменит SQLite, а остальной код этого не заметит.
"""

import json
import logging
import re
from datetime import datetime
from pathlib import Path

from research.config import PROJECT_ROOT
from research.errors import ExportError, InputError
from research.export import export_report
from research.schemas import Evidence, EvidenceAnalysis, Report, ResearchPlan

logger = logging.getLogger(__name__)

RUNS_FOLDER = PROJECT_ROOT / "data" / "runs"
REPORTS_FOLDER = PROJECT_ROOT / "data" / "reports"

_REPORT_ID = re.compile(r"[0-9_-]+")


def new_id() -> str:
    # Микросекунды в имени: два запуска в одну секунду не перезапишут друг друга.
    return f"{datetime.now():%Y-%m-%d_%H-%M-%S-%f}"


def save_run(
    plan: ResearchPlan, evidence: Evidence, analysis: EvidenceAnalysis, stats: dict
) -> Path:
    """Сохранить данные до отчёта: при сбое отчёт можно собрать через --from-run."""
    RUNS_FOLDER.mkdir(parents=True, exist_ok=True)
    path = RUNS_FOLDER / f"{new_id()}.json"
    data = {
        "plan": plan.model_dump(mode="json"),
        "evidence": evidence.model_dump(mode="json"),
        "analysis": analysis.model_dump(mode="json"),
        "stats": stats,
    }
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def load_run(path: Path) -> tuple[ResearchPlan, Evidence, EvidenceAnalysis]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return (ResearchPlan(**data["plan"]), Evidence(**data["evidence"]),
                EvidenceAnalysis(**data["analysis"]))
    except OSError as error:
        raise InputError(f"Не удалось открыть файл исследования: {path}") from error
    except (ValueError, KeyError, TypeError) as error:
        raise InputError(f"В файле нет анализа доказательств: {path}") from error


def save_report(report: Report) -> str:
    """Сохранить отчёт в JSON, Markdown и PDF. Возвращает номер отчёта."""
    report_id = new_id()
    # Сначала JSON: из него можно восстановить остальное. В нём есть и снятые выводы
    # с причинами, в самом отчёте указано только их число.
    path = REPORTS_FOLDER / f"{report_id}.json"
    try:
        REPORTS_FOLDER.mkdir(parents=True, exist_ok=True)
        path.write_text(report.model_dump_json(indent=2), encoding="utf-8")
    except OSError as error:
        logger.error("Отчёт не записан на диск: %s", error)
        raise ExportError("Не удалось сохранить отчёт. Проверьте место на диске.") from error
    try:
        export_report(report, REPORTS_FOLDER, report_id)
    except (ExportError, OSError) as error:
        # Отчёт уже сохранён в JSON и доступен в интерфейсе.
        logger.warning("Файлы для скачивания созданы не все: %s", error)
    return report_id


def report_ids() -> list[str]:
    """Номера сохранённых отчётов, новые первыми."""
    return sorted((path.stem for path in REPORTS_FOLDER.glob("*.json")), reverse=True)


def load_report(report_id: str) -> Report:
    # Номер приходит из адреса страницы: «../» не должно вывести за пределы папки.
    if not _REPORT_ID.fullmatch(report_id):
        raise InputError("Такого отчёта нет.")
    try:
        text = (REPORTS_FOLDER / f"{report_id}.json").read_text(encoding="utf-8")
        return Report.model_validate_json(text)
    except OSError as error:
        raise InputError("Такого отчёта нет.") from error
    except ValueError as error:  # и чужой формат, и нечитаемые символы
        raise InputError("Файл отчёта повреждён или создан другой версией программы.") from error


def report_file(report_id: str, extension: str) -> bytes | None:
    """Готовый файл для скачивания. None, если его нет."""
    if not _REPORT_ID.fullmatch(report_id):
        return None
    path = REPORTS_FOLDER / f"{report_id}.{extension}"
    return path.read_bytes() if path.exists() else None
