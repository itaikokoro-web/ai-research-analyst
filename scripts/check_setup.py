"""Проверка готовности к работе.

python -m scripts.check_setup          бесплатно: Python, настройки, наличие ключей
python -m scripts.check_setup --live   ещё по одному реальному запросу к Claude и Tavily
                                       (меньше $0.01 и 1 кредит Tavily)
"""

import argparse
import sys

from pydantic import BaseModel

from research.clients.llm import LLMClient
from research.clients.web_search import WebSearchClient
from research.config import load_settings
from research.errors import ResearchError
from research.logging_setup import setup_logging


class Ping(BaseModel):
    ok: bool


def main() -> int:
    """Вернуть 0, если всё в порядке, иначе 1."""
    # Чтобы русский текст не ломался при выводе в файл на Windows.
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Проверка готовности проекта")
    parser.add_argument("--live", action="store_true", help="выполнить тестовые запросы")
    args = parser.parse_args()

    print(f"Python {sys.version.split()[0]}")
    try:
        settings = load_settings()
        setup_logging(settings.log_level)
        print(f"Модели: {settings.analysis_model}, {settings.extraction_model}")

        missing = settings.missing_keys()
        if missing:
            print(f"Не заполнены ключи в .env: {', '.join(missing)}")
            return 1
        print("Ключи заполнены")

        if args.live:
            llm = LLMClient(settings)
            # Проверяем обе модели: доступ к каждой нужен отдельно.
            for model in dict.fromkeys([settings.extraction_model, settings.analysis_model]):
                llm.ask(
                    step="check",
                    model=model,
                    system="Это проверка связи.",
                    prompt="Верни ok = true.",
                    output_type=Ping,
                    effort="low",
                )
                print(f"Claude отвечает: {model}")
            print(f"Потрачено: ${llm.total_cost_usd:.4f}")

            results = WebSearchClient(settings).search("European Union AI Act", max_results=1)
            if not results:
                print("Tavily отвечает, но ничего не нашёл")
                return 1
            print("Tavily отвечает")
    except ResearchError as error:
        print(f"Ошибка: {error}")
        return 1

    print("Всё готово")
    return 0


if __name__ == "__main__":
    sys.exit(main())
