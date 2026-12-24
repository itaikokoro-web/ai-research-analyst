"""Options, stopping, report storage and protection against foreign markup."""

from datetime import date
from threading import Event
from types import SimpleNamespace

import pytest

from research import storage
from research.clients.llm import LLMClient
from research.config import Settings
from research.errors import ExportError, InputError, StoppedError
from research.options import DEPTHS, check_options, period_choices
from research.schemas import ResearchOptions
from research.steps.plan import create_plan
from scripts.build_example import build_example
from tests.helpers import FakeLLM
from ui.text import link, plain


def test_options_are_cleaned_and_limited():
    options = check_options(ResearchOptions(topic=" Рынок   труда ", geography="  ", period=" 2026 "))
    assert (options.topic, options.geography, options.period) == ("Рынок труда", None, "2026")
    with pytest.raises(InputError, match="География"):
        check_options(ResearchOptions(topic="Рынок труда", geography="а" * 81))


def test_periods_are_exact_years():
    assert period_choices(date(2026, 12, 24)) == [
        "2025–2026", "2023–2026", "2021–2026", "2026–2031",
    ]


def test_user_limits_reach_the_planner_and_the_plan():
    asked = {}
    questions = [
        SimpleNamespace(direction="Спрос", text=f"Вопрос {i}", queries=[f"a{i}", f"b{i}"],
                        primary=None)
        for i in range(5)
    ]
    example = build_example().plan

    def answer(request):
        asked.update(request)
        draft = SimpleNamespace(
            research_topic="Тема", scope=example.scope, questions=questions,
            preferred_source_types=["статистика"], key_metrics=example.key_metrics,
            potential_biases=["реклама"],
        )
        return SimpleNamespace(status="ok", plan=draft)

    plan = create_plan("Тема", FakeLLM(answer), "m", DEPTHS["quick"], "Польша", "2024–2026")
    assert (plan.scope.geography, plan.scope.time_period) == ("Польша", "2024–2026")
    assert plan.scope.industry == example.scope.industry
    assert len(plan.search_queries) == DEPTHS["quick"].max_queries
    assert all(text in asked["prompt"] for text in ("ровно 5", "Польша", "2024–2026"))


def test_no_paid_request_after_stop():
    stop = Event()
    stop.set()
    llm = LLMClient(Settings(), client=SimpleNamespace(), stop=stop)
    with pytest.raises(StoppedError):
        llm.ask(step="s", model="m", system="", prompt="", output_type=ResearchOptions)


def test_report_survives_a_failed_pdf(monkeypatch, tmp_path):
    def fail(*args):
        raise ExportError("нет шрифта")

    monkeypatch.setattr(storage, "REPORTS_FOLDER", tmp_path)
    monkeypatch.setattr(storage, "export_report", fail)
    report = build_example()
    report_id = storage.save_report(report)
    assert storage.load_report(report_id) == report
    assert storage.report_file(report_id, "pdf") is None


def test_report_number_cannot_leave_the_folder():
    assert storage.report_file("../../.env", "example") is None
    with pytest.raises(InputError):
        storage.load_report("../runs/x")


def test_foreign_text_is_shown_as_text():
    assert plain("**a** [x](http://y) $1$ :red[z] <b>") == (
        r"\*\*a\*\* \[x\]\(http\://y\) \$1\$ \:red\[z\] \<b\>"
    )
    assert link("Сайт", "https://a.com/x (1)") == "[Сайт](https://a.com/x%20%281%29)"
    assert link("Сайт", "javascript:alert(1)") == "Сайт"
