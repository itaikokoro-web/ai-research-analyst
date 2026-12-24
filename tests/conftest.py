import pytest


@pytest.fixture(autouse=True)
def no_retry_delay(monkeypatch):
    """Do not wait before retrying a Tavily request."""
    monkeypatch.setattr("research.clients.web_search.RETRY_DELAY_SECONDS", 0)


@pytest.fixture(autouse=True)
def source_language(monkeypatch):
    """Tests check the source texts; test_i18n.py checks the translations."""
    monkeypatch.setenv("APP_LANGUAGE", "ru")
