"""English and Ukrainian text for the interface and reports.

The program composes its own text in Russian and translates it only when it is shown. This keeps
the requests to the models unchanged, and reports saved earlier open in any language.
The models write conclusions and plans in the language of the site when a run starts.
"""

import json
import os
import re
from datetime import datetime
from functools import cache
from pathlib import Path

LANGUAGES = {"en": "English", "uk": "Українська"}
SOURCE = "ru"
# How the requests to the models name the language of the answer.
_IN_REQUESTS = {"en": "английском", "uk": "украинском", "ru": "русском"}
_MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()

# What a placeholder of a stored sentence may contain.
_PLACEHOLDERS = {
    "n": r"\d+", "total": r"\d+", "id": r"S\d+", "ids": r"S\d+(?:(?:, | и )S\d+)*",
    "others": r"S\d+(?:(?:, | и )S\d+)*",
    "groups": r"S\d[^.]*?", "level": r"\w+", "reason": r"[^:.]+?", "text": r".*",
}


def default_language() -> str:
    """Language of files and terminal output. APP_LANGUAGE: en, uk or ru."""
    language = os.environ.get("APP_LANGUAGE", "").strip().lower()
    return language if language in (*LANGUAGES, SOURCE) else "en"


def answer_language(language: str | None) -> str:
    """Tell the model which language to write in, whatever the topic's language is.

    Without a language the answer follows the topic: that is how the evaluation was run.
    """
    if language is None:
        return ""
    return (f"Пиши свой текст на {_IN_REQUESTS[language]} языке, даже если тема, вопросы или "
            "источники на другом. Дословные цитаты, названия организаций и имена не переводи.")


@cache
def _catalog() -> dict[str, dict[str, str]]:
    path = Path(__file__).with_name("locales.json")
    entries = json.loads(path.read_text(encoding="utf-8"))
    return {source: {"en": en, "uk": uk} for source, (en, uk) in entries.items()}


@cache
def _patterns() -> list[tuple[re.Pattern, str]]:
    """Stored sentences with values inside, such as "Прочитано не полностью: {ids}." (read in
    part).
    """
    found = []
    for source in _catalog():
        names = re.findall(r"{(\w+)}", source)
        if names and all(name in _PLACEHOLDERS for name in names):
            pattern = re.escape(source)
            for name in names:
                pattern = pattern.replace(rf"\{{{name}\}}", f"(?P<{name}>{_PLACEHOLDERS[name]})", 1)
            found.append((re.compile(pattern, re.DOTALL), source))
    # Longer sentences first: a short one may be a part of them.
    return sorted(found, key=lambda item: -len(item[1]))


class Texts:
    """Everything needed to show text in one language."""

    def __init__(self, language: str | None = None):
        self.language = language or default_language()

    def __call__(self, source: str, **values) -> str:
        text = _catalog().get(source, {}).get(self.language, source)
        return text.format(**values) if values else text

    def note(self, text: str) -> str:
        """Translate a composed text from a saved report: an explanation, a gap, a warning."""
        if self.language == SOURCE or not text:
            return text
        if text in _catalog():
            return self(text)
        for pattern, source in _patterns():
            text = pattern.sub(lambda match: self._fill(source, match.groupdict()), text)
        for source in _fixed_sentences():
            if source in text:
                text = text.replace(source, self(source))
        return text

    def reasons(self, text: str) -> str:
        """Reasons such as "за: первичный источник; против: автор не указан"."""
        parts = []
        for part in text.split("; "):
            side, colon, names = part.partition(": ")
            listed = ", ".join(self(name) for name in names.split(", "))
            parts.append(f"{self(side)}{colon}{listed}" if colon else self(part))
        return "; ".join(parts)

    def assumption(self, text: str) -> str:
        """The planner marks its own guesses with "(предположение)", an assumption."""
        return text.replace("(предположение)", f"({self('предположение')})")

    def quote(self, text: str) -> str:
        return f"“{text}”" if self.language == "en" else f"«{text}»"

    def date(self, moment: datetime, time: bool = False) -> str:
        if self.language == "en":
            day = f"{moment.day} {_MONTHS[moment.month - 1]} {moment.year}"
        else:
            day = f"{moment:%d.%m.%Y}"
        return f"{day}, {moment:%H:%M}" if time and self.language == "en" else (
            f"{day} {moment:%H:%M}" if time else day)

    def iso_date(self, value: str) -> str:
        """2026-05-01 → 1 May 2026 or 01.05.2026. An unknown format is shown as it is."""
        try:
            return self.date(datetime.strptime(value[:10], "%Y-%m-%d"))
        except ValueError:
            return value

    def _fill(self, source: str, values: dict[str, str]) -> str:
        for name, value in values.items():
            if name in ("ids", "others", "groups"):
                value = value.replace(" и ", f" {self('и')} ")
            if name == "groups":
                value = re.sub(r"(?<=— )\w+", lambda match: self(match[0]), value)
            if name in ("level", "reason"):
                value = self(value)
            values[name] = value
        return self(source, **values)


@cache
def _fixed_sentences() -> list[str]:
    """Whole sentences without values that explanations are built from."""
    found = [s for s in _catalog() if s.endswith(".") and "{" not in s and len(s) > 12]
    return sorted(found, key=len, reverse=True)
