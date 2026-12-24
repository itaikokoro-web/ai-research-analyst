"""Real models. PAID, about $0.05. An ordinary pytest run skips these tests.

$env:RUN_LIVE_TESTS = "1"; python -m pytest tests/test_live.py

Needed after a change of model or prompts: the other tests do not see how a model behaves.
With RECORD_ANSWERS=1 the answers are written to fixtures/recorded/context.json.
"""

import json
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from research.clients.llm import LLMClient
from research.config import load_settings
from research.steps.context import ContextDraft, check_context
from tests.test_quality import CONTEXT_CASES, RECORDED, context_claim

pytestmark = pytest.mark.skipif(
    os.environ.get("RUN_LIVE_TESTS") != "1", reason="платно: задайте RUN_LIVE_TESTS=1"
)


class Recorder(LLMClient):
    def ask(self, **request):
        self.answer = super().ask(**request)
        return self.answer


def test_context_traps_and_honest_claims():
    settings = load_settings()

    def judge(case):
        llm = Recorder(settings)
        source, claim = context_claim(case)
        accepted, rejected = check_context([claim], [source], llm, settings.extraction_model)
        assert isinstance(llm.answer, ContextDraft)
        if rejected:
            result = "misleading"
        else:
            result = "incomplete" if accepted[0].context_note else "confirmed"
        return case["name"], case["expected"], result, llm.answer.model_dump(mode="json")

    with ThreadPoolExecutor(6) as pool:
        results = list(pool.map(judge, CONTEXT_CASES))
    if os.environ.get("RECORD_ANSWERS") == "1":
        data = {name: answer for name, _, _, answer in results}
        Path(RECORDED / "context.json").write_text(
            json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    assert [(n, r) for n, expected, r, _ in results if r != expected] == []
