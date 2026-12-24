"""Links between steps. The steps themselves are replaced with stubs."""

from types import SimpleNamespace

import pytest

from research import pipeline
from research.config import Settings
from research.errors import InputError
from research.progress import Progress
from research.schemas import Claim, ResearchOptions
from tests.helpers import make_source


def test_bad_topic_does_not_reach_the_model():
    with pytest.raises(InputError):
        pipeline.prepare_plan(ResearchOptions(topic="AI"), Settings(), llm=None)


def test_steps_run_in_order_and_only_verified_claims_are_analysed(monkeypatch):
    order = []

    def replace(name, result):
        def step(*args):
            order.append((name, args))
            return result

        monkeypatch.setattr(pipeline, name, step)

    real, fake = [
        Claim(id=number, source_id="S1", question_id="Q1", statement="s", quote="q", type="fact")
        for number in ("C1", "C2")
    ]
    replace("collect_sources", [])
    rated = [make_source()]
    replace("assess_sources", rated)
    replace("extract_claims", ([real, fake], rated))
    replace("verify_quotes", [real])
    replace("analyze_evidence", SimpleNamespace(evidence_map=[]))
    replace("save_run", None)
    replace("build_report", "черновик")
    replace("verify_findings", "отчёт")

    llm = SimpleNamespace(total_cost_usd=0.0)
    plan = SimpleNamespace(
        language=None,
        search_queries=[], research_questions=[SimpleNamespace(id="Q9", direction="Риски")]
    )
    found = SimpleNamespace(results=["страница"], warnings=["мало страниц"])
    engine = SimpleNamespace(search=lambda queries, max_results: found)
    progress = Progress()
    report = pipeline.run_research(plan, Settings(), llm, engine, progress)

    assert report == "отчёт"
    assert [name for name, _ in order] == [
        "collect_sources", "assess_sources", "extract_claims", "verify_quotes",
        "analyze_evidence", "save_run", "build_report", "verify_findings",
    ]
    calls = dict(order)
    # It is the rated sources that go further.
    assert calls["extract_claims"][0] == rated
    assert calls["analyze_evidence"][0] == [real]
    assert calls["build_report"][2] == [real]
    # The interface sees the numbers and the reasons for missing data.
    assert (progress.stage, progress.pages_found, progress.claims) == ("verify", 1, 1)
    assert progress.warnings[0] == "мало страниц"
    assert "Риски" in progress.warnings[-1]
