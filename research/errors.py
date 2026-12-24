"""Ошибки приложения.

Текст этих ошибок пишется для пользователя, поэтому интерфейс может показать его
как есть. Технические подробности попадают в лог.
"""


class ResearchError(Exception):
    """Общий предок: `except ResearchError` ловит все ожидаемые ошибки приложения."""


class ConfigError(ResearchError):
    """Неверная или неполная настройка: нет ключа, опечатка в числе."""


class InputError(ResearchError):
    """Пользователь ввёл то, с чем нельзя начать исследование."""


class TopicError(InputError):
    """Тема слишком широкая или непонятная. Содержит варианты, как её уточнить."""

    def __init__(self, message: str, suggestions: list[str]):
        super().__init__(message)
        self.suggestions = suggestions


class LLMError(ResearchError):
    """Claude API недоступен или вернул непригодный ответ."""


class SearchError(ResearchError):
    """Поисковый сервис недоступен или отклонил запрос."""


class BudgetExceededError(ResearchError):
    """Исследование достигло лимита расходов."""


class StoppedError(ResearchError):
    """Пользователь остановил исследование."""


class ExportError(ResearchError):
    """Отчёт не удалось сохранить в нужном формате."""
