"""Interface: user scenarios without a browser, internet or cost."""

import time
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from research import jobs, storage
from research.errors import LLMError, TopicError
from research.schemas import ResearchOptions, RunInfo, SourceRef
from scripts.build_example import build_example
from ui.render import margin_quotes_for

APP = Path(__file__).resolve().parent.parent / "app.py"
TOPIC = "Рынок AI-агентов в Европе"


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    """The test sees no real keys or reports and cannot spend anything."""
    for name in ("MAX_COST_USD", "LOG_LEVEL", "ANALYSIS_MODEL", "EXTRACTION_MODEL"):
        monkeypatch.setenv(name, "")
    for name in ("ANTHROPIC_API_KEY", "TAVILY_API_KEY"):
        monkeypatch.setenv(name, "test")
    monkeypatch.setattr(storage, "REPORTS_FOLDER", tmp_path)
    monkeypatch.setattr(jobs, "_jobs", {})
    # Test records must not reach the working log.
    monkeypatch.setattr("research.logging_setup.setup_logging", lambda level: None)

    def forbidden(*args):
        raise AssertionError("тест обратился к платным сервисам")

    monkeypatch.setattr(jobs, "prepare_plan", forbidden)
    monkeypatch.setattr(jobs, "run_research", forbidden)


@pytest.fixture
def app():
    return AppTest.from_file(str(APP), default_timeout=30)


@pytest.fixture(scope="module")
def example():
    return build_example()


def replace_research(monkeypatch, run):
    """Stands in for real research: a function of the progress object."""
    monkeypatch.setattr(jobs, "prepare_plan", lambda *args: build_example().plan)
    monkeypatch.setattr(
        jobs, "run_research", lambda plan, settings, llm, engine, progress, limits: run(progress)
    )


def button(app, label):
    return next(b for b in app.button if b.label == label)


def start(app, topic=TOPIC):
    app.run()
    app.text_area[0].set_value(topic)
    button(app, "Start Research").click().run()
    assert not app.exception
    return app


def wait_until_finished():
    for _ in range(500):
        if not jobs.current_job():
            return
        time.sleep(0.01)
    raise AssertionError("исследование не закончилось")


def texts(app):
    return " ".join(e.value for e in [*app.title, *app.header, *app.subheader, *app.markdown,
                                      *app.caption, *app.info, *app.warning, *app.error])


def test_missing_keys_block_the_start(app, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    app.run()
    assert "ANTHROPIC_API_KEY" in app.warning[0].value
    assert button(app, "Start Research").disabled


def test_bad_settings_are_shown_instead_of_a_crash(app, monkeypatch):
    monkeypatch.setenv("MAX_COST_USD", "много")
    app.run()
    assert not app.exception
    assert "MAX_COST_USD" in app.error[0].value


def test_bad_topic_does_not_start_a_research(app):
    start(app, "AI")
    assert "короткая" in app.error[0].value
    assert not jobs._jobs


def test_from_topic_to_report(app, monkeypatch, example):
    def run(progress):
        progress.start("verify")
        progress.pages_found, progress.sources, progress.claims = 30, 7, 12
        progress.warn("Нет данных по направлению: Спрос.")
        while not release:
            time.sleep(0.01)
        return example.model_copy()

    release = []
    replace_research(monkeypatch, run)
    app.run()
    app.segmented_control(key="depth").set_value("quick")
    app.selectbox(key="geography").set_value("Европа")
    start(app)

    # While work goes on: stage, counters, a warning, and a second run is blocked.
    app.run()
    assert app.title[0].value.startswith("Рынок AI")
    assert app.progress[0].text == "Этап 7 из 7: Проверка выводов"
    assert [m.value for m in app.metric][:3] == ["30", "7", "12"]
    assert "Спрос" in app.warning[0].value
    app.switch_page("app_pages/home.py").run()
    assert button(app, "Start Research").disabled

    # Back through the menu, without an ID in the address. The report opens after completion.
    app.query_params.clear()
    app.switch_page("app_pages/research.py").run()
    release.append(True)
    wait_until_finished()
    app.run()
    assert not app.exception
    assert app.tabs and app.query_params["id"] == storage.report_ids()[0]
    run_info = storage.load_report(storage.report_ids()[0]).run
    assert (run_info.options.geography, run_info.options.depth) == ("Европа", "quick")
    assert "Спрос" in run_info.warnings[0]


def test_unclear_topic_offers_ready_wordings(app, monkeypatch):
    def refuse(*args):
        raise TopicError("Тема слишком широкая.", ["Рынок труда Польши в 2026 году"])

    monkeypatch.setattr(jobs, "prepare_plan", refuse)
    start(app)
    wait_until_finished()
    app.run()
    assert "слишком широкая" in app.error[0].value
    button(app, "Рынок труда Польши в 2026 году").click().run()
    assert app.text_area[0].value == "Рынок труда Польши в 2026 году"


@pytest.mark.parametrize(("error", "shown"), [
    (LLMError("Нет связи с Claude API."), "Нет связи"),
    (RuntimeError("секретные подробности"), "Непредвиденная ошибка"),
])
def test_failure_is_explained_and_can_be_repeated(app, monkeypatch, error, shown):
    def fail(progress):
        raise error

    replace_research(monkeypatch, fail)
    start(app)
    wait_until_finished()
    app.run()
    assert shown in app.error[0].value
    assert "секретные" not in texts(app)
    button(app, "Повторить исследование").click().run()
    assert app.text_area[0].value == TOPIC


def test_stop_ends_the_research(app, monkeypatch):
    def run(progress):
        while True:
            time.sleep(0.01)
            progress.start("extract")

    replace_research(monkeypatch, run)
    start(app)
    button(app, "Остановить").click().run()
    wait_until_finished()
    app.run()
    assert "остановлено" in app.info[0].proto.title
    assert not storage.report_ids()


def test_report_page_shows_every_part(app, example):
    options = ResearchOptions(topic=TOPIC, depth="deep", period="2024–2026")
    run_info = RunInfo(options=options, seconds=95, cost_usd=0.21, tavily_credits=9, warnings=["Мало"])
    report_id = storage.save_report(example.model_copy(update={"run": run_info}))
    app.run()
    app.switch_page("app_pages/report.py")
    app.query_params["id"] = report_id
    app.run()
    assert not app.exception
    assert [tab.label for tab in app.tabs] == [
        "Выводы", "Evidence Mapping", "Источники", "Противоречия", "Ограничения",
        "Обзор и прогнозы",
    ]
    assert {"Executive Summary", "Key Findings", "Финальные выводы"} <= {h.value for h in app.header}
    evidence, sources = [d.value for d in app.dataframe][:2]
    assert len(evidence) == len(example.analysis.evidence_map)
    assert list(sources["Страница"]) == [s.url for s in example.sources]
    assert all(not b.disabled for b in app.get("download_button"))

    app.toggle[0].set_value(True).run()
    disputed = [i for i in example.analysis.evidence_map if i.contradicting_sources]
    assert len(app.dataframe[0].value) == len(disputed)

    button(app, "Повторить исследование").click().run()
    assert app.text_area[0].value == TOPIC
    assert app.session_state["depth"] == "deep"
    assert app.selectbox(key="period").value == "2024–2026"


def test_history_finds_and_opens_reports(app, example):
    app.run()
    app.switch_page("app_pages/history.py").run()
    assert "появятся" in app.info[0].value

    storage.save_report(example)
    (storage.REPORTS_FOLDER / "2020-01-01_00-00-00-000000.json").write_text("{", encoding="utf-8")
    app.run()
    assert "Не удалось прочитать файлов: 1" in texts(app)
    app.text_input[0].set_value("такой темы нет").run()
    assert not [b for b in app.button if b.label == "Открыть отчёт"]
    app.text_input[0].set_value("").run()
    button(app, "Открыть отчёт").click().run()
    assert not app.exception
    assert app.tabs


@pytest.mark.parametrize("report_id", ["", "нет", "../../.env", "2020-01-01_00-00-00-000000"])
def test_wrong_report_address_is_explained(app, report_id):
    app.run()
    app.switch_page("app_pages/report.py")
    app.query_params["id"] = report_id
    app.run()
    assert not app.exception
    assert "Такого отчёта нет" in app.error[0].value


def test_margin_shows_both_sides_of_one_claim_or_none():
    def ref(letter, size=80):
        return SourceRef(source_id="S1", claim_id="C1", url="https://a.example/",
                         quote=letter * size, reliability=None, read_fully=True)

    safe, risky, long = ref("a"), ref("b"), ref("c", 900)
    # One quote supports the first claim and contradicts the second.
    assert margin_quotes_for([([safe], [risky]), ([risky], [safe])]) == [
        ("За", safe), ("Против", risky)]
    # showing one side of a dispute is not allowed
    assert margin_quotes_for([([safe], [long])]) == []
    assert margin_quotes_for([([long], []), ([safe], [])]) == [("", safe)]


def test_home_shows_a_quote_from_the_last_report(app, example):
    app.run()
    assert not [b for b in app.button if b.label == "Открыть отчёт"]  # nothing to show yet
    storage.save_report(example)
    app.run()
    button(app, "Открыть отчёт").click().run()
    assert not app.exception
    assert app.query_params["id"] == storage.report_ids()[0]
