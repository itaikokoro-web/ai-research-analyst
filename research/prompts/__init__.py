"""Тексты промптов. Отдельные файлы проще читать и сравнивать между версиями."""

from pathlib import Path


def load_prompt(name: str) -> str:
    """Прочитать промпт из файла `<name>.md` в этой папке."""
    return (Path(__file__).parent / f"{name}.md").read_text(encoding="utf-8").strip()
