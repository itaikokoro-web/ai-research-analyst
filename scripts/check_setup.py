"""Check that everything is ready to work.

python -m scripts.check_setup          free: Python, settings, presence of keys
python -m scripts.check_setup --live   plus one real request to each model and to Tavily
                                       (under $0.01 and 1 Tavily credit)
"""

import argparse
import sys

from dotenv import load_dotenv
from pydantic import BaseModel

from research.clients.llm import LLMClient
from research.clients.web_search import WebSearchClient
from research.config import PROJECT_ROOT, load_settings
from research.errors import ResearchError
from research.i18n import Texts
from research.logging_setup import setup_logging


class Ping(BaseModel):
    ok: bool


def main() -> int:
    """Return 0 if everything is fine, otherwise 1."""
    # Keeps Cyrillic text intact when output goes to a file on Windows.
    sys.stdout.reconfigure(encoding="utf-8")
    load_dotenv(PROJECT_ROOT / ".env")  # the language is needed before other settings
    t = Texts()
    parser = argparse.ArgumentParser(description=t("Проверка готовности проекта"))
    parser.add_argument("--live", action="store_true", help=t("выполнить тестовые запросы"))
    args = parser.parse_args()

    print(f"Python {sys.version.split()[0]}")
    try:
        settings = load_settings()
        setup_logging(settings.log_level)
        print(f"{t('Модели')}: {settings.analysis_model}, {settings.extraction_model}")

        missing = settings.missing_keys()
        if missing:
            print(f"{t('Не заполнены ключи в .env')}: {', '.join(missing)}")
            return 1
        print(t("Ключи заполнены"))

        if args.live:
            llm = LLMClient(settings)
            # Both models are checked: each needs its own access.
            for model in dict.fromkeys([settings.extraction_model, settings.analysis_model]):
                llm.ask(
                    step="check",
                    model=model,
                    system="Это проверка связи.",
                    prompt="Верни ok = true.",
                    output_type=Ping,
                    effort="low",
                )
                print(f"{t('Claude отвечает')}: {model}")
            print(f"{t('Потрачено')}: ${llm.total_cost_usd:.4f}")

            results = WebSearchClient(settings).search("European Union AI Act", max_results=1)
            if not results:
                print(t("Tavily отвечает, но ничего не нашёл"))
                return 1
            print(t("Tavily отвечает"))
    except ResearchError as error:
        print(f"{t('Ошибка')}: {t.note(str(error))}")
        return 1

    print(t("Всё готово"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
