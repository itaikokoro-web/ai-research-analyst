"""Application errors.

Their text is written for the user, so the interface may show it as it is.
Technical details go to the log.
"""


class ResearchError(Exception):
    """Common ancestor: `except ResearchError` catches every expected application error."""


class ConfigError(ResearchError):
    """A wrong or incomplete setting: a missing key, a typo in a number."""


class InputError(ResearchError):
    """The user entered something research cannot start with."""


class TopicError(InputError):
    """The topic is too broad or unclear. Contains suggestions for narrowing it down."""

    def __init__(self, message: str, suggestions: list[str]):
        super().__init__(message)
        self.suggestions = suggestions


class LLMError(ResearchError):
    """The Claude API is unavailable or returned an unusable answer."""


class SearchError(ResearchError):
    """The search service is unavailable or rejected the request."""


class BudgetExceededError(ResearchError):
    """The research run reached its spending limit."""


class StoppedError(ResearchError):
    """The user stopped the research."""


class ExportError(ResearchError):
    """The report could not be saved in the required format."""
