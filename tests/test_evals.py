"""The evaluation itself can be wrong too, so its calculations are tested separately."""

import json
import random

from evals import run_cases
from evals.judge import change_number, with_controls
from evals.score import letters, share


def test_interval_is_wide_for_a_small_sample():
    result = share(3, 3)
    assert result["share"] == 1
    assert result["low"] < 0.5  # three successes of three are not yet "100% reliability"


def test_empty_sample_is_not_reported_as_zero():
    assert share(0, 0)["share"] is None


def test_quote_comparison_ignores_only_punctuation():
    assert letters("Рост — 15,5%!") == letters("рост 15 5")
    assert letters("рост 15") != letters("рост 16")


def test_number_is_really_changed():
    assert change_number("Доля выросла до 25% за год") == "Доля выросла до 45.5% за год"
    assert change_number("Закон принят в 2024 году") is None


def test_planted_error_does_not_repeat_a_shown_example():
    items = [{"key": str(i), "text": f"Рост {i}0%", "evidence": f"цитата {i}"} for i in range(1, 7)]
    result = with_controls(items, random.Random(1))
    planted = [item for item in result if item["control"]]
    assert len(result) == 5 and len(planted) == 1
    assert planted[0]["key"] not in {item["key"] for item in result if not item["control"]}


def test_interrupted_case_runs_again(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(run_cases, "FOLDER", tmp_path)
    monkeypatch.setattr(run_cases, "load_settings", lambda: None)
    monkeypatch.setattr(run_cases, "load_dataset", lambda: [{"id": "A"}, {"id": "B"}])
    monkeypatch.setattr("sys.argv", ["run_cases", "--limit", "1"])
    monkeypatch.setattr("sys.stdout.reconfigure", lambda **_: None, raising=False)
    done = []

    def fake(case, settings):
        done.append(case["id"])
        return {"status": "report", "cost_usd": 0.0, "seconds": 0, "message": ""}

    monkeypatch.setattr(run_cases, "run_case", fake)
    (tmp_path / "A.json").write_text(json.dumps({"status": "report"}), "utf-8")
    (tmp_path / "B.json").write_text(json.dumps({"status": "error"}), "utf-8")
    run_cases.main()
    assert done == ["B"]
