"""Translations: no source Russian text is left on screen, in files or in messages."""

import json
import re
import string
from pathlib import Path

import pytest
from fpdf import FPDF

from research import storage
from research.export import export_report
from research.export.document import build_document
from research.export.markdown import to_markdown
from research.i18n import LANGUAGES, SOURCE, Texts, _catalog
from research.steps.evidence import describe_gap
from scripts.build_example import build_example
from tests.test_app import APP, isolated  # noqa: F401
from tests.test_quality import RECORDED, replay

ROOT = Path(__file__).resolve().parent.parent
RUSSIAN_ONLY = re.compile("[ыэёъЫЭЁЪ]")  # Ukrainian does not have these letters
CYRILLIC = re.compile("[А-Яа-яЁёІіЇїЄєҐґ]")


def leftovers(text, language):
    found = (CYRILLIC if language == "en" else RUSSIAN_ONLY).findall(text)
    return [line for line in text.splitlines()
            if (CYRILLIC if language == "en" else RUSSIAN_ONLY).search(line)] if found else []


def fields(text):
    return sorted(name for _, name, _, _ in string.Formatter().parse(text) if name)


def test_every_entry_has_both_languages_and_the_same_fields():
    for source, translations in _catalog().items():
        assert set(translations) == set(LANGUAGES)
        for language, text in translations.items():
            assert text and fields(text) == fields(source), source
            assert not leftovers(text, language), text


def test_every_text_in_the_code_is_in_the_catalog():
    files = [ROOT / "app.py", *(ROOT / "app_pages").glob("*.py"), *(ROOT / "ui").glob("*.py"),
             ROOT / "research" / "export" / "document.py", ROOT / "research" / "export" / "pdf.py",
             ROOT / "research" / "export" / "markdown.py"]
    call = re.compile(r"""(?<![\w.])(?:self\.)?t\(\s*((?:"(?:[^"\\]|\\.)*"\s*)+)""")
    missing = []
    for path in files:
        for match in call.finditer(path.read_text(encoding="utf-8")):
            parts = re.findall(r'"(?:[^"\\]|\\.)*"', match[1])
            source = "".join(json.loads(p.replace("\\$", "\\\\$").replace("\\\\\\$", "\\\\$"))
                             for p in parts)
            if CYRILLIC.search(source) and source not in _catalog():
                missing.append((path.name, source))
    assert missing == []


@pytest.mark.parametrize("language", LANGUAGES)
def test_report_files_are_fully_translated(language, tmp_path):
    report = build_example(language)
    text = to_markdown(build_document(report, language))
    assert leftovers(text, language) == []
    markdown, pdf = export_report(report, tmp_path, "r", language)
    assert markdown.exists() and pdf.stat().st_size > 10_000
    assert FPDF  # a font with Cyrillic was found, otherwise export_report would raise an error


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("case", [p.stem for p in RECORDED.glob("*.json") if p.stem != "context"])
def test_explanations_of_real_research_are_translated(case, language):
    """Model texts stay in the language of the topic, everything the program writes is translated.
    """
    analysis, _, _ = replay(case)
    note = Texts(language).note
    for item in analysis.evidence_map:
        text = note(item.explanation)
        # The caveat from the page was written by a model, so it is not translated.
        text = re.sub(r"(?:Caveat on the page|Застереження на сторінці) S\d+:.*", "", text)
        assert leftovers(text, language) == []
        gap = note(describe_gap(item))
        assert leftovers(gap.replace(item.claim, ""), language) == []
    for limitation in analysis.limitations:
        assert leftovers(note(limitation), language) == []


def test_source_language_is_left_alone():
    report = build_example()
    assert to_markdown(build_document(report)) == to_markdown(build_document(report, SOURCE))
    assert Texts(SOURCE).note("Прочитано не полностью: S1.") == "Прочитано не полностью: S1."


def test_values_are_kept_and_ordered():
    en = Texts("en")
    assert en.note("За: независимых источников 2, надёжность: S1 и S3 — высокая; S2 — низкая.") == (
        "For: independent sources 2, reliability: S1 and S3 — high; S2 — low.")
    assert en.note("H2: недостаточно данных для утверждения «Рынок растёт»") == (
        "H2: not enough data for “Рынок растёт”")
    assert en.note("Отобрано мало источников: 3. Выводы будут ненадёжными.") == (
        "Few sources were selected: 3. The conclusions will be unreliable.")
    assert en.reasons("за: первичный источник, указан автор; против: старше 3 лет") == (
        "for: first-hand source, author named; against: older than 3 years")
    assert en.iso_date("2026-05-01") == "1 May 2026"
    assert Texts("uk").iso_date("2026-05-01") == "01.05.2026"
    assert en.iso_date("весна") == "весна"


@pytest.mark.parametrize("language", LANGUAGES)
def test_pages_are_fully_translated(language, monkeypatch, isolated):  # noqa: F811
    from streamlit.testing.v1 import AppTest

    monkeypatch.setenv("APP_LANGUAGE", language)
    app = AppTest.from_file(str(APP), default_timeout=30).run()

    def check():
        assert not app.exception
        shown = [e.value for e in [*app.title, *app.header, *app.subheader, *app.markdown,
                                   *app.caption, *app.info, *app.warning, *app.error]]
        shown += [w.label for w in [*app.button, *app.text_area, *app.text_input, *app.selectbox,
                                    *app.metric, *app.tabs, *app.toggle]]
        shown += [str(column) for d in app.dataframe for column in d.value.columns]
        shown += [option for box in app.selectbox for option in box.options]
        assert leftovers("\n".join(map(str, shown)), language) == []

    check()
    report_id = storage.save_report(build_example(language))
    app.run()
    check()
    for page in ("history", "research", "report"):
        app.switch_page(f"app_pages/{page}.py")
        if page == "report":
            app.query_params["id"] = report_id
        app.run()
        check()


def test_language_can_be_switched(monkeypatch, isolated):  # noqa: F811
    from streamlit.testing.v1 import AppTest

    monkeypatch.setenv("APP_LANGUAGE", "en")
    app = AppTest.from_file(str(APP), default_timeout=30).run()
    assert app.title[0].value.startswith("Answers you can check")
    app.segmented_control(key="language").set_value("uk").run()
    assert app.title[0].value.startswith("Відповідь")
    app.switch_page("app_pages/history.py").run()
    assert app.title[0].value == "Історія досліджень"
