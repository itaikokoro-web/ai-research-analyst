"""Записать настоящие ответы модели для тестов планировщика.

python -m scripts.record_plans              все темы
python -m scripts.record_plans economics    только указанные

Нужен после изменения промпта или модели. Делает по одному платному запросу на тему
и перезаписывает tests/fixtures/plans/. Сами тесты потом работают без сети.
"""

import json
import sys
from concurrent.futures import ThreadPoolExecutor

from research.clients.llm import LLMClient
from research.config import PROJECT_ROOT, load_settings
from research.errors import TopicError
from research.steps.plan import create_plan

FOLDER = PROJECT_ROOT / "tests" / "fixtures" / "plans"

TOPICS = {
    "technology": "Насколько перспективен рынок AI-агентов в Европе в ближайшие 3–5 лет?",
    "economics": "Как повышение минимальной зарплаты влияет на занятость в Польше?",
    "education": "Улучшают ли AI-репетиторы результаты школьников по математике?",
    "healthcare": "Насколько эффективна телемедицина при наблюдении пациентов с диабетом 2 типа?",
    "green_tech": "Когда зелёный водород станет дешевле серого в ЕС?",
    "too_broad": "Искусственный интеллект",
    "unclear": "синий быстро потому стол вчера",
}


class RecordingLLM(LLMClient):
    """Обычный клиент, который запоминает последний ответ модели."""

    def ask(self, **request):
        self.answer = super().ask(**request)
        return self.answer


def record(name: str) -> float:
    settings = load_settings()
    llm = RecordingLLM(settings)
    try:
        create_plan(TOPICS[name], llm, settings.analysis_model)
    except TopicError as error:  # отклонённая тема — тоже нужный нам ответ
        print(f"{name}: {error}")
    data = {"topic": TOPICS[name], "answer": llm.answer.model_dump(mode="json")}
    text = json.dumps(data, ensure_ascii=False, indent=2)
    (FOLDER / f"{name}.json").write_text(text + "\n", encoding="utf-8")
    print(f"{name}: попыток {len(llm.calls)}, ${llm.total_cost_usd:.4f}")
    return llm.total_cost_usd


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    FOLDER.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(max_workers=4) as pool:
        print(f"Всего: ${sum(pool.map(record, sys.argv[1:] or TOPICS)):.4f}")
