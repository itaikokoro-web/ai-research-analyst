"""Проверка пользовательского ввода до того, как он вызовет платные запросы."""

from research.errors import InputError
from research.text import one_line

MIN_TOPIC_LENGTH = 10
MAX_TOPIC_LENGTH = 500


def validate_topic(raw: str) -> str:
    """Вернуть очищенную тему или объяснить, что с ней не так."""
    topic = one_line(raw)

    if not topic:
        raise InputError("Введите тему исследования.")
    if len(topic) < MIN_TOPIC_LENGTH:
        raise InputError(
            f"Тема слишком короткая: нужно не меньше {MIN_TOPIC_LENGTH} символов. "
            "Сформулируйте её как вопрос."
        )
    if len(topic) > MAX_TOPIC_LENGTH:
        raise InputError(
            f"Тема слишком длинная: {len(topic)} символов при максимуме {MAX_TOPIC_LENGTH}."
        )
    words = [word for word in topic.split() if any(char.isalpha() for char in word)]
    if not words:
        raise InputError("В теме должны быть слова, а не только цифры и знаки.")
    if len(words) == 1:
        raise InputError("Одного слова мало. Напишите, что именно вы хотите выяснить.")
    return topic
