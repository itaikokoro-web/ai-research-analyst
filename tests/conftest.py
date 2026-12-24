import pytest


@pytest.fixture(autouse=True)
def no_retry_delay(monkeypatch):
    """Не ждать перед повтором запроса к Tavily."""
    monkeypatch.setattr("research.clients.web_search.RETRY_DELAY_SECONDS", 0)
