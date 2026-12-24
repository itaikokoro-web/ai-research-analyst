"""Настройки, проверка ввода и логирование."""

import logging

import pytest

from research.config import load_settings
from research.errors import ConfigError, InputError
from research.logging_setup import LOGGER_NAME, setup_logging
from research.validation import validate_topic


def test_defaults_and_missing_keys():
    settings = load_settings({"MAX_COST_USD": "", "TAVILY_API_KEY": "  "})
    assert settings.max_cost_usd == 0.50
    assert settings.missing_keys() == ["ANTHROPIC_API_KEY", "TAVILY_API_KEY"]


def test_keys_are_hidden_when_settings_are_printed():
    settings = load_settings({"ANTHROPIC_API_KEY": "secret-a", "TAVILY_API_KEY": "secret-t"})
    assert settings.missing_keys() == []
    assert "secret" not in repr(settings)


@pytest.mark.parametrize(
    "env",
    [
        {"MAX_COST_USD": "много"},
        {"MAX_COST_USD": "0"},
        {"MAX_COST_USD": "nan"},
        {"MAX_COST_USD": "21"},
        {"SEARCH_CACHE_DAYS": "-1"},
        {"SEARCH_CACHE_DAYS": "неделя"},
        {"ANALYSIS_MODEL": "unknown-model"},
        {"LOG_LEVEL": "LOUD"},
    ],
)
def test_bad_settings_are_rejected(env):
    with pytest.raises(ConfigError):
        load_settings(env)


def test_topic_is_cleaned():
    assert validate_topic("  Рынок\n AI-агентов   в Европе ") == "Рынок AI-агентов в Европе"


@pytest.mark.parametrize("topic", ["", "   \n", "AI", "Криптовалюты", "1234567890 ???", "а" * 501])
def test_bad_topics_are_rejected(topic):
    with pytest.raises(InputError):
        validate_topic(topic)


@pytest.fixture
def clean_logger():
    """Вернуть логгер в исходное состояние, чтобы не влиять на другие тесты."""
    logger = logging.getLogger(LOGGER_NAME)
    saved = logger.handlers[:], logger.propagate, logger.level
    logger.handlers = []
    yield logger
    for handler in logger.handlers:
        handler.close()
    logger.handlers, logger.propagate, logger.level = saved


def test_repeated_logging_setup_does_not_duplicate_records(clean_logger, tmp_path):
    setup_logging("INFO", tmp_path)
    setup_logging("INFO", tmp_path)
    logging.getLogger("research.test").info("проверка")
    assert (tmp_path / "app.log").read_text(encoding="utf-8").count("проверка") == 1
