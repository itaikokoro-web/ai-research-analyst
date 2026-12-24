"""The answer is in the language of the site, and every quote leads to its site."""

import json
from pathlib import Path

import pytest

from research import jobs, storage
from research.config import Settings
from research.export.document import build_document, site_name
from research.export.markdown import to_markdown
from research.i18n import LANGUAGES
from research.pipeline import collect_evidence, prepare_plan
from research.schemas import ResearchOptions
from research.steps.consistency import claims_no_data
from research.steps.context import ContextDraft
from research.steps.extract import ExtractionDraft
from research.steps.plan import PlannerAnswer
from research.steps.report import ReportDraft, build_report
from research.text import numbers_supported
from scripts.build_example import build_example
from tests.helpers import FakeLLM, make_source
from tests.test_app import APP, TOPIC, button, isolated  # noqa: F401
from ui.data import find_specimen, load_report, load_summary, report_language

NAMES = {"en": "английском", "uk": "украинском", "ru": "русском"}
PLANS = Path(__file__).parent / "fixtures" / "plans"
PAGE = "Sales rose by 15% in 2025 in the whole region."


def ask_every_writing_step(language):
    """Requests of all steps where a model writes text, for a question asked in Russian."""
    requests = {}
    planned = json.loads(next(PLANS.glob("*.json")).read_text(encoding="utf-8"))
    planned = planned.get("answer", planned)

    def answer(request):
        requests[request["step"]] = request["prompt"]
        kind = request["output_type"]
        if kind is PlannerAnswer:
            return PlannerAnswer(**planned)
        if kind is ExtractionDraft:
            return ExtractionDraft(methodology_quote=None, limitation_quotes=[], claims=[dict(
                question_id="Q1", quote=PAGE, statement="Sales rose by 15%.", type="fact",
                data_period=None, original_source=None, figures=[], dates=[], organizations=[])])
        if kind is ContextDraft:
            return ContextDraft(verdicts=[])
        return ReportDraft(summary=[], key_findings=[], overview=[], outlook=[], conclusions=[])

    llm = FakeLLM(answer)
    plan = prepare_plan(ResearchOptions(topic=TOPIC, language=language), Settings(), llm)
    collect_evidence(plan, [make_source(text=PAGE)], Settings(), llm)
    example = build_example()
    build_report(plan, example.analysis, example.claims, example.sources, llm, "m")
    return plan, requests


@pytest.mark.parametrize("language", NAMES)
def test_every_writing_step_is_told_the_language_of_the_site(language):
    plan, requests = ask_every_writing_step(language)
    assert plan.language == language
    assert set(requests) == {"plan", "extract", "context", "report"}
    for step, prompt in requests.items():
        assert f"на {NAMES[language]} языке" in prompt, step
        # The rule stands outside the page tag: inside it the model would treat it as data.
        assert "page_" not in prompt.split(f"на {NAMES[language]} языке")[1], step


def test_without_a_language_requests_are_the_ones_that_were_evaluated():
    _, requests = ask_every_writing_step(None)
    assert not any("языке, даже если" in prompt for prompt in requests.values())
    assert "на том же языке, что и тема" in requests["extract"]


@pytest.mark.parametrize("language", LANGUAGES)
def test_russian_question_on_a_translated_site(language, monkeypatch, isolated):  # noqa: F811
    from streamlit.testing.v1 import AppTest

    started = []

    def plan(options, *args):
        started.append(options)
        return build_example(language).plan

    monkeypatch.setenv("APP_LANGUAGE", "en")
    monkeypatch.setattr(jobs, "prepare_plan", plan)
    monkeypatch.setattr(jobs, "run_research", lambda *args: build_example(language))
    app = AppTest.from_file(str(APP), default_timeout=30).run()
    app.segmented_control(key="language").set_value(language).run()
    app.text_area[0].set_value(TOPIC)
    app.button(key="start").click().run()
    assert not app.exception
    assert (started[0].topic, started[0].language) == (TOPIC, language)


def test_home_page_shows_a_report_in_the_language_of_the_site(monkeypatch, isolated):  # noqa: F811
    from streamlit.testing.v1 import AppTest

    ids = {language: storage.save_report(build_example(language)) for language in ("en", "uk", "ru")}
    for function in (find_specimen, load_report, load_summary, report_language):
        function.clear()
    assert {number: report_language(number) for number in ids.values()} == {
        number: language for language, number in ids.items()}
    monkeypatch.setenv("APP_LANGUAGE", "en")
    app = AppTest.from_file(str(APP), default_timeout=30).run()
    expected = find_specimen(ids["en"])["text"]
    assert any(expected.split(",")[0] in m.value.replace("\\", "") for m in app.markdown)


def test_a_quote_is_followed_by_a_link_to_its_site():
    assert site_name("https://www.oecd.org/x?a=1") == "oecd.org"
    report = build_example("en")
    text = to_markdown(build_document(report, "en"))
    quotes = [line for line in text.splitlines() if line.startswith("> ") and "“" in line]
    sites = {f"[{site_name(s.url)}]({s.url})" for s in report.sources}
    assert quotes and all(any(line.endswith(site) for site in sites) for line in quotes)


def test_checks_understand_ukrainian():
    assert claims_no_data("Зібрані джерела не підтверджують, що ринок зростає.")
    assert claims_no_data("Даних недостатньо, щоб порівняти країни.")
    assert claims_no_data("There is not enough data to compare the countries.")
    assert not claims_no_data("Щеплення не спричиняє аутизму.")
    assert numbers_supported("Ризик діабету 2 типу зріс на 15%.", "T2DM risk rose by 15%")
